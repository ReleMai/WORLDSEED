from __future__ import annotations

from worldseed.systems.regional_markets import calculate, bulk_orders
from worldseed.systems import caravan_orders, ocean_trade

from worldseed.systems.crafting_ingredients import resolve_recipe_inputs, max_recipe_batches
from worldseed.systems.household_economy import food_items
from worldseed.systems.market_exchange import input_orders
from worldseed.systems.industry import Industry
from worldseed.systems.careers import place_apprentices

from collections import defaultdict
from contextlib import ExitStack

from worldseed.content.registry import ContentRegistry, SettlementProcessDef
from worldseed.core.rng import hash_u64
from worldseed.core.coords import WorldPos
from worldseed.systems.history import HistorySystem
from worldseed.systems.state import CaravanState, LaborReservationState, LivingWorldState, MarketTransactionState, TradeRouteState, TheftRecordState
from worldseed.systems.pathfinding import HierarchicalPathfinder

BASE_PRICE = {
    "core:wheat": 4, "core:turnip": 5, "core:meat": 9, "core:hide": 12,
    "core:wood": 5, "core:stone": 4, "core:iron_ore": 14, "core:coal": 10, "core:charcoal": 12,
    "core:wooden_bowl": 7, "core:cooked_meat": 13,
    "core:wheat_seed": 3, "core:turnip_seed": 3, "core:relic": 120,
    "core:iron_bloom": 28, "core:steel_billet": 55,
    "core:medicinal_herb": 5, "core:herbal_tonic": 18, "core:soap": 10,
    "core:fiber": 4, "core:bark": 3, "core:clay_lump": 4, "core:largemouth_bass": 20,
    "core:flour": 6, "core:bread": 11, "core:woven_cloth": 14, "core:leather": 18,
    "core:small_ale": 12, "core:clay_pot": 9, "core:dressed_stone": 9, "core:smoked_fish": 18,
}
TARGET = {
    "core:wheat": 120, "core:turnip": 80, "core:meat": 35, "core:hide": 20,
    "core:wood": 70, "core:stone": 70, "core:iron_ore": 30, "core:coal": 30,
    "core:wooden_bowl": 18, "core:cooked_meat": 28,
    "core:wheat_seed": 25, "core:turnip_seed": 20, "core:iron_bloom": 15,
    "core:medicinal_herb": 20, "core:herbal_tonic": 16, "core:soap": 24,
    "core:fiber": 36, "core:bark": 28, "core:clay_lump": 30, "core:largemouth_bass": 24,
    "core:flour": 36, "core:bread": 28, "core:woven_cloth": 18, "core:leather": 18,
    "core:small_ale": 24, "core:clay_pot": 14, "core:dressed_stone": 24, "core:smoked_fish": 18,
}

# Aggregate labor composition. Named NPCs are representatives; this pool models the rest of a town.
MAX_TRADE_PARTNERS = 6

LABOR_SHARES = {
    "farmer": 22, "miner": 8, "lumberjack": 5, "carpenter": 4, "cook": 3,
    "hunter": 5, "smith": 4, "merchant": 6, "guard": 6, "healer": 4,
    "scholar": 3, "herder": 4, "miller": 3, "baker": 3, "butcher": 3,
    "fisher": 3, "weaver": 3, "tanner": 2, "brewer": 2, "potter": 2, "mason": 3,
}

_SPECIALIZATION = {
    "core:field_wheat":"farming", "core:field_turnip":"farming",
    "core:field_beans":"farming", "core:field_corn":"farming", "core:field_pumpkin":"farming",
    "core:logging":"logging", "core:quarrying":"mining", "core:iron_mining":"mining",
    "core:coal_mining":"mining", "core:clay_gathering":"mining", "core:livestock_husbandry":"livestock",
}


def working_population(population):
    """Able hands before sickness, quarantine and occupational assignments."""
    return max(1, int(population) * 55 // 100)


class EconomySystem:
    regional_calculation = staticmethod(calculate)

    def __init__(self, state: LivingWorldState, registry: ContentRegistry, world_seed: bytes, history: HistorySystem):
        self.state = state
        self.registry = registry
        self.seed = world_seed
        self.history = history
        self.pathfinder = HierarchicalPathfinder(state, world_seed)
        self._route_town_ids: set[str] = set()
        self.workplace_logistics=None
        self.commerce = None
        self.route_planner=None
        from worldseed.systems.caravan_freight import Freight
        self.freight = Freight(self)
        self.sea_crews = ocean_trade.reserve_crews(state)
        self.passing_ships = {}  # Visible-cell index, rebuilt by the shipping clock.
        self.physical_labor_authorities=[]
        self.world=None
        self._supplied_labor_workers={}
        self.employment = None
        self.foods=food_items(registry)
        self.food_kcal = {i: registry.items[i].calories for i in self.foods
                          if i in registry.items and getattr(registry.items[i], 'calories', 0) > 0}
        self.targets=dict(TARGET)
        for proc in registry.settlement_processes.values():
            target=max(0,int(getattr(proc,"market_target",0)))
            if target:
                self.targets[proc.priority_good]=max(target,self.targets.get(proc.priority_good,0))
        self.industry = Industry(self)

    def attach_workplace_logistics(self,system)->None:
        self.workplace_logistics=system
        if system is not None:
            system.economy=self
            system.physical_labor_authorities=self.physical_labor_authorities
            self.world=getattr(getattr(system,"physicalization",None),"world",None) or self.world
    def attach_route_planner(self,system)->None:self.route_planner=system
    def attach_physical_labor_authority(self,system)->None:
        if system is not None and system not in self.physical_labor_authorities:
            self.physical_labor_authorities.append(system)

    def _physical_worker_claim(self,town,proc,workers:int,day:int)->int:
        claimed=0
        remaining=max(0,int(workers))
        for authority in self.physical_labor_authorities:
            fn=getattr(authority,"abstract_worker_claim",None)
            if not callable(fn):continue
            amount=max(0,int(fn(town,proc,int(day),remaining)))
            amount=min(remaining,amount)
            claimed+=amount;remaining-=amount
            if remaining<=0:break
        return claimed

    def _price(self, item: str, stock: int) -> int:
        base = BASE_PRICE.get(item, self.registry.items.get(item).base_value if item in self.registry.items else 5)
        target = self.targets.get(item, 30)
        scarcity = max(25, min(400, (target * 100) // max(1, stock)))
        return max(1, (base * scarcity) // 100)

    def _market_kcal(self, town):
        return sum(self.food_kcal.get(i, 0) * q for i, q in town.stocks.items() if q > 0)

    def _local_price(self, town, item, market_kcal=None):
        stock = town.stocks.get(item, 0)
        if item in self.foods:
            # Staple targets are quoted for a market serving 100 residents.
            # Bound the effect in tiny outposts and cities with hinterlands.
            population = max(25, min(125, town.population))
            kcal = self.food_kcal.get(item, 0)
            available = stock * 100 // population
            target = self.targets.get(item, 30)
            if kcal and available < target:
                # Buyers can switch foods. Other calories soften scarcity at
                # half weight, but only real surpluses earn below-base prices.
                if market_kcal is None:
                    market_kcal = self._market_kcal(town)
                other = max(0, market_kcal - stock * kcal)
                available = min(target, available + other * 50 // (kcal * population))
            stock = available
        return self._price(item, stock)

    def ensure_currency(self, settlement) -> None:
        if settlement.currency_id:
            return
        culture=self.state.cultures.get(settlement.culture_id)
        faction=self.state.factions.get(settlement.faction_id)
        root=(culture.name.split()[0] if culture and culture.name else "Local")
        settlement.currency_id=f"currency:{settlement.faction_id}"
        settlement.currency_name=f"{root} Mark"
        settlement.currency_value=80+int(hash_u64(self.seed,"currency-value",settlement.faction_id)%41)
        settlement.barter_enabled=True

    def update_prices(self) -> None:
        for s in self.state.settlements.values():
            self.ensure_currency(s)
            goods = set(self.targets) | set(s.stocks)
            total = self._market_kcal(s)
            s.prices = {g: self._local_price(s, g, total) for g in goods}

    def _occupation_pool(self, town, active_cases):
        working = working_population(town.population)
        # Disease removes some labor from production without requiring every
        # anonymous resident to become an entity. Quarantine also suppresses
        # merchant activity while shifting capacity toward care.
        prevalence=min(100,active_cases*100//max(1,town.population))
        working=max(1,working*(100-min(45,prevalence//2))//100)
        pool = {occ: working * pct // 100 for occ, pct in LABOR_SHARES.items()}
        if town.quarantine_level>0:
            merchant_loss=pool.get("merchant",0)*town.quarantine_level//120
            pool["merchant"]=max(0,pool.get("merchant",0)-merchant_loss)
            pool["healer"]=pool.get("healer",0)+merchant_loss//2
        used = sum(pool.values())
        pool["general"] = max(0, working - used)
        # Local conditions shift labor rather than conjuring output.
        if town.food_stress > 45:
            shift = min(pool.get("general", 0), max(1, working // 20))
            pool["general"] -= shift
            pool["farmer"] += shift
        faction = self.state.factions.get(town.faction_id)
        if faction and faction.at_war:
            shift = min(pool.get("general", 0) + pool.get("merchant", 0) // 3, max(1, working // 15))
            from_general = min(pool.get("general", 0), shift)
            pool["general"] -= from_general
            pool["guard"] += from_general
        return pool

    def _build_labor_pool(self, town) -> None:
        active_cases=sum(d.infected for d in self.state.diseases.values() if d.settlement_id==town.uid and d.infected>0)
        pool = self._occupation_pool(town, active_cases)
        from worldseed.systems.civic_leagues import allocate_civic_labor
        allocate_civic_labor(town, pool)
        crew = self.freight.crews.get(town.uid)
        if crew:
            self.freight.reserve_crew(pool,crew)
        town.labor_pool = pool
        ocean_trade.hire_crew(town, self.sea_crews.get(town.uid, 0))
        town.unemployment = pool.get("general", 0)

    def _labor_contexts(self, settlement_id=None):
        """Group physical references once at midnight. Cargo and money stay live."""
        contexts = defaultdict(lambda: (defaultdict(list), defaultdict(list)))
        for npc in self.state.npcs.values():
            if npc.alive and npc.age >= 16 and (settlement_id is None or npc.settlement_id == settlement_id):
                contexts[npc.settlement_id][0][npc.occupation].append(npc)
        for container in self.state.containers.values():
            if container.property_id and (settlement_id is None or container.settlement_id == settlement_id):
                contexts[container.settlement_id][1][container.property_id].append(container)
        return contexts

    def _labor_supply_context(self, town):
        return self._labor_contexts(town.uid)[town.uid]

    def _recipe_missing(self, town, proc):
        """Whether public stock is short of any ingredient for anonymous labor."""
        recipe = self.registry.recipes.get(str(proc.recipe_id))
        if recipe is None:
            return any(town.stocks.get(iid, 0) < qty for iid, qty in proc.inputs.items())
        return resolve_recipe_inputs(recipe, town.stocks, self.registry) is None

    def _job_demand(self, town, proc, pressure):
        """Local demand, potential aggregate score and availability of fixed inputs."""
        good = proc.priority_good
        gap = self.targets.get(good, 30) - town.stocks.get(good, 0)
        bonus = pressure.get(good, 0) if gap > 0 else 0
        score = max(0, gap)
        if getattr(proc, "named_only", False) or (proc.knowledge and proc.knowledge not in town.knowledge):
            score = 0
        supplied = True
        for iid, qty in proc.inputs.items():
            if town.stocks.get(iid, 0) < qty:
                supplied = False
                if not getattr(proc, "recipe_id", ""):
                    score //= 4
        if proc.id == "core:iron_smelt_charcoal" and not town.stocks.get("core:charcoal"):
            # A private bin can still make a named smith's offer viable.
            score = 0
        if proc.id == "core:charcoal_burn" and getattr(self.state, "charcoal_stacks", {}):
            from .coal_man import yard_ids
            if any(uid in self.state.charcoal_stacks for uid in yard_ids(self, town)):
                gap, score = max(1, gap), max(1, score)
        return gap + bonus, score + bonus if score else 0, supplied

    def _labor_demand(self, town, processes, pressure):
        return {p.id: self._job_demand(town, p, pressure) for p in processes}

    def _shortage_score(self, town, proc: SettlementProcessDef, supply_context=None, *, score=None) -> int:
        if score is None:
            score = self._job_demand(town, proc, {})[1]
        if score<=0:
            return 0
        if getattr(proc,"recipe_id",""):
            # An absent tool/catalyst blocks anonymous production just as an
            # absent ingredient does. Only a supplied named worker may reserve
            # that job; a catalog of unavailable crafts cannot absorb town labor.
            if not self._recipe_missing(town,proc) and self._recipe_prerequisites(town,proc):return score
            workers,containers=supply_context or self._labor_supply_context(town)
            supplied=[]
            for npc in workers.get(proc.occupation,()):
                owned=[container for property_id in {npc.home_id,npc.workplace_id}-{''}
                       for container in containers.get(property_id,())]
                if any(callable(getattr(authority,"can_supply_process",None))
                       and authority.can_supply_process(npc,town,proc,owned_containers=owned)
                       for authority in self.physical_labor_authorities):supplied.append(npc.uid)
            self._supplied_labor_workers[proc.id]=set(supplied)
            if not supplied:return 0
        return score

    def _recipe_prerequisites(self,town,proc)->bool:
        recipe=self.registry.recipes.get(str(getattr(proc,"recipe_id","") or ""))
        if recipe is None:return True
        if recipe.knowledge and recipe.knowledge not in town.knowledge:return False
        inventory=town.stocks
        if any(inventory.get(iid,0)<qty for iid,qty in recipe.catalysts.items()):return False
        for quality,minimum in recipe.tool_qualities.items():
            if not any(qty>0 and iid in self.registry.items
                       and self.registry.items[iid].quality(quality)>=int(minimum)
                       for iid,qty in inventory.items()):return False
        physical=getattr(self.workplace_logistics,"physicalization",None)
        skeleton=physical.skeleton_for(town.uid) if physical else None
        if recipe.station and skeleton is not None:
            structures=getattr(skeleton,"structures",None)
            live={s.uid for s in structures if not s.destroyed} if structures is not None else None
            return self._station_available(skeleton, recipe.station, live)
        return True

    @staticmethod
    def _station_available(skeleton, station, live):
        from worldseed.systems.workshops import STATION_PIECE_ALIASES
        return any((live is None or p.structure_plan_id in live)
                   and STATION_PIECE_ALIASES.get(p.piece_id) == station for p in skeleton.pieces)

    def freshwater_available(self,town)->bool:
        physical=getattr(self.workplace_logistics,"physicalization",None)
        skeleton=physical.skeleton_for(town.uid) if physical else None
        if skeleton is not None:
            lookup=getattr(physical,"structure_by_id",None)
            for piece in skeleton.pieces:
                definition=self.registry.settlement_pieces.get(piece.piece_id)
                if definition is None or "well" not in definition.tags:continue
                structure=lookup(piece.structure_plan_id) if callable(lookup) else None
                if structure is None or not structure.destroyed:return True
        world=self.world or getattr(physical,"world",None)
        environment=getattr(world,"environment_at",None)
        if not callable(environment):return False
        resources=getattr(environment(WorldPos(town.x,town.y,0)),"resources",None)
        return int(getattr(resources,"freshwater",0))>=45

    def _local_assignment(self, town, day, processes, supply_context, capacity, needs=None):
        """Pick one immediately executable batch before dividing the remaining labor."""
        return self._best_work_offer(self._local_work_offers(town, day, processes, supply_context, capacity, needs))

    def _local_work_offers(self, town, day, processes, supply_context, capacity, needs=None):
        """Visit workers and consult the physical authorities in their original order."""
        workers, containers = supply_context
        priorities = [a.local_work_priority for a in self.physical_labor_authorities
                      if callable(getattr(a, "local_work_priority", None))]
        if not priorities:
            return
        for npc in workers.get(processes[0].occupation, ()):
            if not npc.workplace_id:
                continue
            owned = [store for prop in sorted({npc.home_id, npc.workplace_id} - {""})
                     for store in containers.get(prop, ())]
            for proc in processes:
                if proc.workers > capacity or (proc.knowledge and proc.knowledge not in town.knowledge):
                    continue
                demand = (needs[proc.id][0] if needs is not None else
                          self.targets.get(proc.priority_good, 30) - town.stocks.get(proc.priority_good, 0))
                if demand <= 0 and proc.occupation != "farmer":
                    continue
                priority = max(rank(npc, town, proc, owned, day*1440) for rank in priorities)
                yield priority, demand, proc.id, npc.uid

    @staticmethod
    def _best_work_offer(offers):
        # An existing crop still needs tending or harvesting even when
        # the market has enough to discourage new planting.
        best = min(((-priority, -demand, process, worker)
                    for priority, demand, process, worker in offers
                    if priority and (demand > 0 or priority > 1)), default=None)
        return best[2:] if best else None

    def _food_relief(self, town, workers):
        """Move spare labor to the town's actual fields before pantries run out."""
        if "farming" not in town.resource_specializations or not town.crop_ids:
            return False
        residents=sum(1 for group in workers.values() for n in group
                      if (h:=self.state.households.get(n.family_uid)) and h.logistics_mode=="exact")
        if not residents:
            return False
        # Active residents eat at the table, typically twice each day.
        daily = self._food_need_for_population(town.population-residents) + 2*residents
        if sum(town.stocks.get(i,0) for i in self.foods) >= 4*daily:
            return False
        pool=town.labor_pool
        # Budget three portions per ordinary field hand. A named farmer may
        # spend the shift tending or planting instead of returning a batch.
        target=(daily+2)//3 + int(bool(workers.get("farmer")))
        extra=min((pool["general"]+1)//2, max(0,target-pool.get("farmer",0)))
        pool["general"]-=extra
        pool["farmer"]=pool.get("farmer",0)+extra
        town.unemployment=pool["general"]
        return True

    def _reserve_labor(self, town, day: int, supply_context=None) -> list[tuple[SettlementProcessDef, int]]:
        if supply_context is None:
            supply_context = self._labor_supply_context(town)
        with ExitStack() as scope:
            if supply_context[0]:
                for authority in self.physical_labor_authorities:
                    if callable(getattr(type(authority), "labor_quotes", None)):
                        scope.enter_context(authority.labor_quotes(town))
            return self._assign_labor(town, day, supply_context)

    def _assign_labor(self, town, day, supply_context):
        self._supplied_labor_workers={}
        self._build_labor_pool(town)
        relief=self._food_relief(town,supply_context[0])
        from .coal_man import reserve_shift
        reserve_shift(self, town)
        by_occ: dict[str, list[SettlementProcessDef]] = defaultdict(list)
        specializations=set(getattr(town,"resource_specializations",()) or ())
        crops=set(getattr(town,"crop_ids",()) or ())
        for proc in self.registry.settlement_processes.values():
            required=_SPECIALIZATION.get(proc.id) or getattr(proc,"required_specialization","")
            if required=="freshwater" and not self.freshwater_available(town):continue
            if required and required!="freshwater" and specializations and required not in specializations:
                continue
            if proc.id.startswith("core:field_") and crops and proc.priority_good not in crops:
                continue
            by_occ[proc.occupation].append(proc)
        network = self.industry.network(self)
        _, pressure = network.plan(self, town, self.industry.materials)
        place_apprentices(self, town, supply_context[0], by_occ, pressure, day)
        # A trade with neither a crew nor a named worker cannot borrow labor.
        # Exclude it before pricing hundreds of jobs in distant small towns.
        by_occ = {occ: rows for occ, rows in by_occ.items()
                  if town.labor_pool.get(occ, 0) > 0 or supply_context[0].get(occ)}
        needs = self._labor_demand(town, [p for rows in by_occ.values() for p in rows], pressure)
        assignments: list[tuple[SettlementProcessDef, int]] = []
        preferred = {}
        for occ, processes in sorted(by_occ.items()):
            available = town.labor_pool.get(occ, 0)
            lead = self._local_assignment(town, day, processes, supply_context,
                                          available + town.labor_pool["general"], needs)
            process_id, worker_uid = lead or ("", "")
            if lead:
                preferred[worker_uid] = process_id
                # Percentages can round a small village's only supplied trade
                # down to zero, or leave a two-worker furnace short one hand.
                extra = max(0, self.registry.settlement_processes[process_id].workers - available)
                town.labor_pool["general"] -= extra
                town.unemployment = town.labor_pool["general"]
                available += extra
                town.labor_pool[occ] = available
            if available <= 0:
                continue
            # A shortage can only commission a recipe with actual supplies.
            scores = [(self._shortage_score(town, p, supply_context, score=needs[p.id][1]), p)
                      for p in processes if needs[p.id][1] or p.id == process_id]
            if lead and not any(score for score, p in scores if p.id == process_id):
                # Private supplies and standing crops are available to this
                # worker alone. Do not also commission an anonymous batch.
                self._supplied_labor_workers[process_id] = {worker_uid}
                scores = [(max(1, score) if p.id == process_id else score, p) for score, p in scores]
            if relief and occ=="farmer":
                # Do not allocate an idle worker to a field with no seed or
                # divert the last grain to seed saving while kitchens are bare.
                fields=[(score,p) for score,p in scores if score>0 and
                        (p.id==process_id or (p.id.startswith("core:field_") and
                            needs[p.id][2]))]
                if fields:scores=fields
            scores = [(score, p) for score, p in scores if score > 0]
            if not scores:
                continue
            scores.sort(key=lambda pair: (pair[1].id != process_id, -pair[0], pair[1].id))
            for proc, workers, chosen in self._labor_shares(scores, available, process_id, worker_uid, preferred):
                if chosen is not None:
                    self._supplied_labor_workers[proc.id]=chosen
                uid = f"labor:{town.uid}:{proc.id}"
                self.state.labor_reservations[uid] = LaborReservationState(uid, town.uid, proc.id, occ, workers, day, workers > 0, [])
                if workers:
                    assignments.append((proc, workers))
        self._bind_representative_labor(town, day, self._supplied_labor_workers, preferred,
                                        workers=supply_context[0])
        if self.state.player_employment.get("specialty") == "artisan":
            from . import contract_batches
            contract_batches.reserve(self, town, day, assignments, supply_context[0])
        # Consume supplier output only after it reaches the real market ledger.
        # Stable ordering retains crew priority within each production stage.
        assignments.sort(key=lambda pair: network.depth.get(pair[0].priority_good, 0))
        return assignments

    def _labor_shares(self, scores, available, process_id, worker_uid, preferred):
        """Plan whole crews in shortage order. One supplier can cover only one job."""
        total = sum(score for score, _ in scores)
        minimum = min((p.workers for _, p in scores), default=1)
        left = available
        reserved = set()
        result = []
        for idx, (score, proc) in enumerate(scores):
            workers = left if idx == len(scores) - 1 else min(left, max(proc.workers, available * score // max(1, total)))
            workers -= workers % proc.workers
            if workers <= 0 and left >= proc.workers:
                workers = proc.workers
            workers = min(workers, left)
            chosen = None
            if proc.id in self._supplied_labor_workers:
                eligible = sorted(self._supplied_labor_workers[proc.id] - reserved,
                                  key=lambda uid: (preferred.get(uid) != proc.id, uid))
                workers = min(workers, len(eligible) * max(1, int(proc.workers)))
                chosen = set(eligible[:workers // max(1, int(proc.workers))])
                reserved.update(chosen)
            if worker_uid and proc.id == process_id:
                reserved.add(worker_uid)
            left -= workers
            result.append((proc, workers, chosen))
            if left < minimum:
                break
        return result

    def _bind_representative_labor(self, town, day: int, supplied_workers=None, preferred=None, *, workers=None) -> None:
        """Bind named representatives to aggregate labor slots without duplicating output."""
        reservations=[
            row for row in self.state.labor_reservations.values()
            if row.settlement_id==town.uid and row.assigned_day==day and row.active and row.workers>0
        ]
        if preferred is None:
            preferred = {uid: row.process_id for row in reservations for uid in row.representative_uids}
        if supplied_workers is None:
            # Existing bound representatives persist through reload and later
            # same-day arrivals, even when their goods have left market stocks.
            supplied_workers={}
            for row in reservations:
                proc=self.registry.settlement_processes[row.process_id]
                if getattr(proc,"recipe_id","") and (self._recipe_missing(town,proc) or not self._recipe_prerequisites(town,proc)):
                    supplied_workers[row.process_id]=set(row.representative_uids)
        reservations.sort(key=lambda row: (row.process_id, row.uid))
        supplied = set().union(*supplied_workers.values())
        candidates = ((npc for group in workers.values() for npc in group) if workers is not None else
                      (npc for npc in self.state.npcs.values() if npc.alive and npc.settlement_id==town.uid and npc.age>=16))
        representatives=sorted(
            candidates,
            key=lambda npc:(npc.uid not in preferred, npc.uid not in supplied, npc.uid),
        )
        slots = self._representative_slots(reservations, representatives, supplied_workers, preferred, day)
        if workers is not None and workers.get("unemployed"):
            from .workplace_hiring import fill_crews
            fill_crews(self, town, representatives, reservations, slots, supplied_workers, day)
        for row in reservations:
            row.representative_uids = []
        for npc, index in zip(representatives, slots, strict=True):
            if npc.work_assignment_day!=day:npc.work_hours_today=0
            npc.work_assignment_day=day
            npc.assigned_process_id=""
            if index >= 0:
                row = reservations[index]
                row.representative_uids.append(npc.uid)
                npc.assigned_process_id = row.process_id

        for authority in self.physical_labor_authorities:
            review = getattr(authority, "review_workshop", None)
            if review:
                for npc in representatives:
                    review(npc, town, day)

    def _representative_slots(self, rows, representatives, supplied, preferred, day):
        """Choose reservation indices before updating either side of each binding."""
        by_occ = defaultdict(list)
        for i, row in enumerate(rows):
            by_occ[row.occupation].append(i)
        used = [0] * len(rows)
        result = []
        for npc in representatives:
            if npc.employment and npc.employment["reserved_day"] == day:
                result.append(-1)
                continue
            choices = (i for i in by_occ[npc.occupation]
                       if used[i] < max(1, rows[i].workers // max(1, self.registry.settlement_processes[rows[i].process_id].workers))
                       and (rows[i].process_id not in supplied or npc.uid in supplied[rows[i].process_id]))
            index = min(choices, key=lambda i: (
                rows[i].process_id != preferred.get(npc.uid),
                rows[i].process_id not in supplied,
                used[i] * 1000 // max(1, rows[i].workers),
                -rows[i].workers,
                rows[i].process_id,
            ), default=-1)
            if index >= 0:
                used[index] += 1
            result.append(index)
        return result

    def ensure_work_assignments(self, town, minute: int) -> None:
        """Prepare today's authoritative jobs without running production.

        New settlements must not wait for their first midnight to start exact
        work. Existing same-day reservations and completed hours are preserved.
        """
        day=int(minute)//1440
        unbound=any(npc.alive and npc.age>=16 and npc.settlement_id==town.uid
                    and npc.work_assignment_day!=day for npc in self.state.npcs.values())
        if not unbound:return
        current=any(row.settlement_id==town.uid and row.assigned_day==day
                    for row in self.state.labor_reservations.values())
        if current:self._bind_representative_labor(town,day)
        else:self._reserve_labor(town,day)

    def representative_work(self, npc, town, minute: int) -> str:
        """Record physical work against today's aggregate assignment."""
        day=int(minute)//1440
        if npc.work_assignment_day!=day:
            self.ensure_work_assignments(town,minute)
        if self.commerce and npc.occupation == "merchant" and npc.workplace_id:
            from .merchant_counters import restock
            from .caravan_consignments import counter_shift
            counter_shift(self.commerce, npc, town, minute)
            restock(self.commerce, npc, town, minute)
        if not npc.assigned_process_id:
            return ""
        reservation=self.state.labor_reservations.get(f"labor:{town.uid}:{npc.assigned_process_id}")
        if reservation is None or reservation.assigned_day!=day or not reservation.active:
            npc.assigned_process_id=""
            return ""
        npc.work_hours_today=min(24,npc.work_hours_today+1)
        if npc.uid not in reservation.representative_uids:
            reservation.representative_uids.append(npc.uid)
        return npc.assigned_process_id

    def _production_bonus(self,town,proc:SettlementProcessDef)->int:
        culture=self.state.cultures.get(town.culture_id);religion=self.state.religions.get(town.religion_id);bonus=100
        if proc.occupation=="farmer" and religion and "harvest" in religion.domains:bonus+=15
        if proc.occupation in ("smith","carpenter") and culture and "craft" in culture.values:bonus+=10
        from worldseed.systems.civic_leagues import equipment_bonus
        return bonus + equipment_bonus(town, proc)

    def _run_process(self, town, proc: SettlementProcessDef, workers: int, day:int|None=None, minute:int=0) -> int:
        if getattr(proc,"required_specialization","")=="freshwater" and not self.freshwater_available(town):return 0
        if getattr(proc,"named_only",False):return 0
        if not self._recipe_prerequisites(town,proc):return 0
        bonus=self._production_bonus(town,proc)
        if day is not None and self.physical_labor_authorities:
            workers=max(0,int(workers)-self._physical_worker_claim(town,proc,int(workers),int(day)))
            if workers<=0:return 0
        if proc.id == "core:charcoal_burn":
            from .coal_man import aggregate
            return aggregate(self, town, workers, minute)
        if self.workplace_logistics is not None and day is not None:
            return self.workplace_logistics.run_process(town,proc,workers,int(day),int(minute),bonus)
        batches = workers // max(1, proc.workers)
        if batches <= 0:return 0
        recipe=self.registry.recipes.get(str(getattr(proc,"recipe_id","") or ""))
        if recipe and recipe.input_tags:
            batches=max_recipe_batches(recipe,town.stocks,self.registry,batches)
            if batches<=0:return 0
            costs=resolve_recipe_inputs(recipe,town.stocks,self.registry,batches)
        else:
            for iid,qty in proc.inputs.items():batches=min(batches,town.stocks.get(iid,0)//max(1,qty))
            if batches<=0:return 0
            costs={iid:qty*batches for iid,qty in proc.inputs.items()}
        from . import meal_quality, ore_quality
        grade, marked = ore_quality.aggregate_charge(self.state, town.uid, costs, batches)
        ore_quality.consume_metal(self.state, town.uid, costs)
        meal_quality.move(self.state, costs, town.uid)
        for iid,qty in costs.items():town.stocks[iid]=town.stocks.get(iid,0)-qty
        for iid,qty in proc.outputs.items():
            amount = max(1,qty*batches*bonus//100)
            town.stocks[iid] = town.stocks.get(iid,0) + amount
            if marked:
                ore_quality.workshop_output(self, town.uid, iid, min(amount, marked*qty), grade, minute)
        return batches

    @staticmethod
    def _food_need_for_population(population:int)->int:
        population=max(0,int(population))
        return 0 if population<=0 else max(1,(population+2)//3)

    def daily_update(self, minute: int) -> None:
        day = minute // 1440
        self.sea_crews = ocean_trade.reserve_crews(self.state)
        from .crew_watch import unbilled
        at_sea = unbilled(self.state,minute)
        contexts = self._labor_contexts()
        merchants = {uid: by_role["merchant"] for uid, (by_role, _) in contexts.items() if by_role.get("merchant")}
        for town in self.state.settlements.values():
            if town.population <= 0:
                continue
            assignments = self._reserve_labor(town, day, contexts.pop(town.uid, ({}, {})))
            for proc, workers in assignments:
                self._run_process(town,proc,workers,day,minute)
            # Food is physically consumed after production, so bad harvests propagate immediately.
            represented=sum(len(h.member_uids) for h in self.state.households.values() if h.settlement_id==town.uid and h.last_consumed_minute==minute)
            aggregate_population=max(0,town.population-represented-at_sea[town.uid])
            food_need = self._food_need_for_population(aggregate_population)
            shortage = food_need
            for item_id in self.foods:
                eaten = min(shortage, max(0, town.stocks.get(item_id, 0)))
                if eaten and town.uid in self.state.meal_grades:
                    from .meal_quality import move
                    move(self.state, {item_id:eaten}, town.uid)
                town.stocks[item_id] = town.stocks.get(item_id, 0) - eaten
                shortage -= eaten
                if shortage <= 0:break
            self._consume_crafted_goods(town,minute,aggregate_population)
            old_stress = town.food_stress
            town.food_stress = max(0, min(100, town.food_stress + shortage * 3 - (2 if shortage == 0 else 0)))
            if old_stress < 60 <= town.food_stress:
                self.history.record("famine", f"Food scarcity grips {town.name}.", minute, town.region_x, town.region_y, [town.uid], salience=55)
        self.update_prices()
        self._record_market_history(minute)
        self._ensure_routes(minute)
        if self.employment is not None:
            self.employment.daily_update(minute)
        caravan_orders.upkeep(self,minute)
        caravan_orders.workshop_requests(self,minute)
        ocean_trade.dispatch(self, minute, merchants)
        self._create_caravans(minute)

    def _consume_crafted_goods(self,town,minute:int,population:int)->dict[str,int]:
        """Aggregate residents use real market goods on authored replacement cycles.

        Exact household inventories are excluded. Components continue to flow
        into recipes; foods use the ordinary hunger basket above. These cycles
        represent wearing out implements, clothing and household supplies,
        preserving demand without deleting a named worker's carried goods.
        """
        if population<=0:return {}
        day=int(minute)//1440;used={};seen=set()
        for proc in sorted(self.registry.settlement_processes.values(),key=lambda p:p.id):
            interval=max(0,int(getattr(proc,"consumption_days",0)))
            if not interval:continue
            for iid in sorted(proc.outputs):
                if iid in seen or iid in self.foods:continue
                seen.add(iid)
                # Stable staggering prevents every supply from expiring on the
                # same calendar day and depends only on authoritative town ID.
                if day%interval!=int(hash_u64(self.seed,"goods-use",town.uid,iid)%interval):continue
                count=min(max(0,int(town.stocks.get(iid,0))),max(1,int(population)//80))
                if count:
                    town.stocks[iid]-=count;used[iid]=count
        from worldseed.systems.civic_leagues import use_tools
        use_tools(town,day,self.seed,used)
        if used:
            from .ore_quality import consume_metal
            consume_metal(self.state, town.uid, used)
            if self.state.artifacts or town.uid in self.state.meal_grades:
                from .crafting_quality import retire_consumed_artifacts
                retire_consumed_artifacts(self.state, self.registry, used, owner=town.uid,
                                          minute=minute, reason="Worn out in settlement service")
            self.record_transaction(town.uid,"settlement_goods_use",town.uid,town.uid,
                                    copper_value=0,minute=int(minute),requested=used)
        return used

    def _record_market_history(self, minute: int) -> None:
        # Daily samples are intentionally bounded to roughly one in-game year.
        # This supports terminal trend graphs and economic diagnosis without
        # allowing time-series state to grow forever.
        for town in self.state.settlements.values():
            for good,price in sorted(town.prices.items()):
                rows=town.market_history.setdefault(good,[])
                rows.append([int(minute),int(price),int(town.stocks.get(good,0))])
                if len(rows)>120:del rows[:-120]

    def monthly_update(self, minute: int) -> None:
        for s in self.state.settlements.values():
            if s.food_stress < 20 and s.population < 600:
                growth=max(1,s.population//50)
                # Route centrality is a consequence of the physical transport
                # graph: connected market towns attract slightly more growth,
                # but housing still bounds exact active settlements.
                growth+=max(0,int(getattr(s,"route_centrality",0))//45)
                frontier=str(getattr(s,"frontier_status","core"))
                if frontier=="contested":
                    growth=max(0,growth-1-int(getattr(s,"border_pressure",0))//50)
                elif frontier=="frontier":
                    growth=max(0,growth-1)
                if s.housing_capacity>0:growth=min(growth,max(0,s.housing_capacity-s.population))
                s.population += max(0,growth)
            elif s.food_stress > 80:
                s.population = max(5, s.population - max(1, s.population // 40))

    def _route_opportunity(self, a, b) -> int:
        """Cheap deterministic estimate used before expensive route planning.

        A settlement should not maintain a complete directed graph to every
        other realized settlement. Nearby partners are preferred, but severe
        price/stock complementarity can pull one or two more distant markets
        into the bounded partner set.
        """
        opportunity=0
        goods=set(a.stocks)|set(b.stocks)|set(self.targets)
        for good in goods:
            surplus=max(0,a.stocks.get(good,0)-self.targets.get(good,30))
            if surplus<=0:continue
            pa=self._import_price(a, good)
            pb=self._import_price(b, good)
            opportunity=max(opportunity,surplus*max(0,pb-pa))
        return min(1000,opportunity)

    def _ensure_routes(self, minute: int) -> None:
        towns = sorted(self.state.settlements.values(), key=lambda t:t.uid)
        town_ids={t.uid for t in towns}
        if self.route_planner is not None and int(getattr(self.route_planner,"version",0))>=3:
            refresh=(town_ids!=self._route_town_ids) or not self.route_planner.active_plans() or ((minute//1440)%30==0)
            plans=self.route_planner.sync_network(towns,persist=True) if refresh else self.route_planner.active_plans()
            self._route_town_ids=town_ids
            valid={p.uid for p in plans}
            # v3 removes the old independently-planned economy route graph.
            for uid,route in list(self.state.trade_routes.items()):
                if not route.physical_route_id or route.physical_route_id not in valid:
                    self.state.trade_routes.pop(uid,None)
                    continue
                a=self.state.settlements.get(route.origin);b=self.state.settlements.get(route.destination)
                plan=self.route_planner.plan_by_uid(route.physical_route_id)
                infra=self.state.route_infrastructure.get(route.physical_route_id)
                if not a or not b or plan is None or infra is None:continue
                faction_a=self.state.factions.get(a.faction_id)
                hostile=bool(faction_a and b.faction_id in faction_a.at_war)
                merchants=a.labor_pool.get("merchant",max(1,a.population//20))
                market_capacity=max(2,(32+merchants*5)*(100-a.quarantine_level)//100)
                road_cap=160 if plan.route_class=="maintained_road" else 100 if plan.route_class=="road" else 55
                physical_capacity=0 if infra.blocked else max(1,road_cap*max(10,infra.condition)//100)
                route.capacity=min(market_capacity,physical_capacity) if physical_capacity else 0
                route.danger=min(100,int(plan.danger)+(100-infra.condition)//3+a.food_stress//5+b.food_stress//6+
                                 (45 if hostile else 0)+a.quarantine_level//5+b.quarantine_level//8+
                                 (35 if infra.blocked else 0))
                route.travel_minutes=max(180,int(plan.cost)*5)*100//max(10,infra.condition)
            return
        full_refresh=(town_ids!=self._route_town_ids) or not self.state.trade_routes or ((minute//1440)%30==0)
        if not full_refresh:
            # Daily scarcity/war changes route danger, but expensive macro path
            # geometry only rebuilds monthly or when the settlement graph changes.
            for route in self.state.trade_routes.values():
                a=self.state.settlements.get(route.origin);b=self.state.settlements.get(route.destination)
                if not a or not b:continue
                faction_a=self.state.factions.get(a.faction_id);hostile=bool(faction_a and b.faction_id in faction_a.at_war)
                route.danger=min(95,max(0,route.distance*3+a.food_stress//5+b.food_stress//6+(45 if hostile else 0)))
            return
        self._route_town_ids=town_ids
        valid:set[str]=set()
        for a in towns:
            ranked=[]
            for b in towns:
                if a.uid==b.uid:continue
                rough=abs(a.region_x-b.region_x)+abs(a.region_y-b.region_y)
                if rough>12:continue
                faction_a=self.state.factions.get(a.faction_id)
                hostile=bool(faction_a and b.faction_id in faction_a.at_war)
                opportunity=self._route_opportunity(a,b)
                # Distance remains the dominant cost; opportunity may promote a
                # complementary market, while active war strongly demotes it.
                rank=rough*100 + (500 if hostile else 0) - min(450,opportunity//4)
                ranked.append((rank,rough,b.uid,b))
            ranked.sort(key=lambda row:(row[0],row[1],row[2]))
            for _,_,_,b in ranked[:MAX_TRADE_PARTNERS]:
                route_plan=self.pathfinder.regional_path((a.region_x,a.region_y),(b.region_x,b.region_y))
                dist=route_plan.distance
                if dist>12:continue
                uid=f"route:{a.uid}>{b.uid}";valid.add(uid)
                faction_a=self.state.factions.get(a.faction_id)
                hostile=bool(faction_a and b.faction_id in faction_a.at_war)
                danger=min(95,route_plan.danger+a.food_stress//5+b.food_stress//6+(45 if hostile else 0)+a.quarantine_level//5+b.quarantine_level//8)
                merchants=a.labor_pool.get("merchant",max(1,a.population//20))
                capacity=max(2,(20+merchants*3)*(100-a.quarantine_level)//100)
                waypoints=[f"{rx},{ry}" for rx,ry in route_plan.regions]
                chunk_waypoints=[f"{cx},{cy}" for cx,cy in self.pathfinder.chunk_corridor((a.x,a.y),(b.x,b.y))]
                if uid in self.state.trade_routes:
                    r=self.state.trade_routes[uid]
                    r.distance,r.danger,r.capacity=dist,danger,capacity
                    r.waypoints=waypoints;r.travel_minutes=route_plan.travel_minutes;r.chunk_waypoints=chunk_waypoints
                else:
                    self.state.trade_routes[uid]=TradeRouteState(uid,a.uid,b.uid,dist,danger,capacity,minute,0,waypoints,route_plan.travel_minutes,chunk_waypoints)
        for uid in [uid for uid in self.state.trade_routes if uid not in valid]:
            self.state.trade_routes.pop(uid,None)

    def start_caravans(self, minute: int) -> None:
        """Open charter markets after the strategic startup network is ready."""
        for town in self.state.settlements.values():
            if town.founding_population and 'general' not in town.labor_pool:
                self._build_labor_pool(town)
        if not self.state.trade_routes:
            self._ensure_routes(minute)
        self.update_prices()
        caravan_orders.upkeep(self,minute)
        self.freight.dispatch(minute)

    def _create_caravans(self, minute: int) -> None:
        # Several suppliers can quote against one treasury. Count the orders
        # already on the road without reserving or minting any copper.
        busy = self.freight.dispatch(minute)
        committed = defaultdict(int)
        for c in self.state.caravans.values():
            if c.status != "traveling":
                continue
            if self._route_vanished(c, minute):
                continue
            if c.leader:
                buyer = self.state.settlements.get(c.market_uid)
                if buyer and not c.returning:
                    committed[buyer.uid] += self.freight._value(buyer,c.goods)
                continue
            busy.add(c.destination if c.returning else c.origin)
            buyer = self.state.settlements.get(c.destination)
            if buyer and not c.returning:
                committed[c.destination] += sum(q * self._import_price(buyer, g) for g, q in c.goods.items())
        from .grain_relief import dispatch
        dispatch(self, busy, committed, minute)
        caravan_orders.regional_pickups(self, busy, minute)
        for route, good, qty in bulk_orders(self, busy, committed, minute):
            self._dispatch(route, good, qty, minute)
        for route, good, qty in input_orders(self, minute, busy, set(committed)):
            self._dispatch(route, good, qty, minute)

    def _dispatch(self, route, good, qty, minute):
        a, b = self.state.settlements[route.origin], self.state.settlements[route.destination]
        from .water_freight import ferry_load
        qty, handling = ferry_load(self, route, good, qty, minute)
        if qty <= 0:
            return
        a.stocks[good] -= qty
        travel = (route.travel_minutes or max(360, route.distance * 720)) + handling
        uid = self.state.uid("caravan")
        self.freight._move({good: qty}, a.uid, uid, minute)
        self.state.caravans[uid] = CaravanState(
            uid=uid, origin=a.uid, destination=b.uid, goods={good: qty}, wealth=0,
            depart_minute=minute, arrive_minute=minute + travel, status="traveling",
            route_id=route.uid, cargo_value=qty * a.prices.get(good, BASE_PRICE.get(good, 5)),
            guards=max(0, a.labor_pool.get("guard", 0) // 3))
        route.last_used_minute = minute
        passage = f" Ferry loading adds {handling} minutes." if handling else ""
        self.history.record("caravan_departure", f"A caravan left {a.name} for {b.name} carrying {qty} {good}.{passage}",
                            minute, a.region_x, a.region_y, [uid, a.uid, b.uid], salience=8)

    def _import_price(self, town, good):
        price = town.prices.get(good)
        return max(1, price if price is not None else self._local_price(town, good))

    def _route_vanished(self, c, minute):
        # Old abstract shipments never had a route ID. A shipment tied to a
        # deleted edge cannot use that fallback to skip a broken connection.
        if not c.route_id or c.route_id in self.state.trade_routes:
            return False
        caravan_orders.broken(self,c,minute)
        c.status = "lost"
        town = self.state.settlements.get(c.destination)
        if town:
            self.history.record("caravan_lost", f"A caravan bound for {town.name} lost its route.",
                                minute, town.region_x, town.region_y, [c.uid], salience=45)
        return True

    def _return_unsold(self, c, origin, dest, goods, minute):
        # A rejected shipment must cross the road again before the supplier
        # can spend its stock. Legacy networks can lack a reverse market edge.
        back = next((r for r in self.state.trade_routes.values()
                     if r.origin == dest.uid and r.destination == origin.uid), None)
        route = back or self.state.trade_routes.get(c.route_id)
        travel = route.travel_minutes if route and route.travel_minutes else max(1, c.arrive_minute - c.depart_minute)
        uid = self.state.uid("caravan")
        if route:
            from .water_freight import passage_delay
            travel += passage_delay(self, route, goods, minute)
        self.freight._move(goods, c.uid, uid, minute)
        self.state.caravans[uid] = CaravanState(
            uid, dest.uid, origin.uid, goods, 0, minute, minute + travel, returning=True,
            route_id=route.uid if route else "", guards=c.guards,
            cargo_value=sum(q * self._import_price(origin, g) for g, q in goods.items()))
        self.history.record("caravan_return", f"{dest.name} could not pay for {sum(goods.values())} units. "
                            f"The unsold cargo is heading back to {origin.name}.",
                            minute, dest.region_x, dest.region_y, [uid, dest.uid, origin.uid], salience=8)

    def process_caravans(self, minute: int) -> None:
        if self.state.merchant_ships:
            ocean_trade.advance(self, minute)
        self.freight.hold_closed_roads(minute)
        due = (c for c in self.state.caravans.values() if c.status == "traveling" and c.arrive_minute <= minute)
        for c in sorted(due, key=lambda c: (c.arrive_minute, c.uid)):
            dest = self.state.settlements.get(c.destination)
            origin = self.state.settlements.get(c.origin)
            if not dest or not origin or self._route_vanished(c, minute):
                caravan_orders.broken(self,c,minute)
                c.status = "lost"
                continue
            route = self.state.trade_routes.get(c.route_id)
            if route:
                road = self.state.route_infrastructure.get(route.physical_route_id)
                if route.capacity <= 0 or (road and road.blocked):
                    # Stay on the road with the same cargo and risk roll.
                    # The next coarse check can cross after repairs or a detour.
                    c.arrive_minute = minute + 60
                    continue
            if route and route.physical_route_id and self.route_planner is not None:
                self.route_planner.record_usage(route.physical_route_id,minute,1)
            danger = route.danger if route else 20
            effective_danger = max(0, danger - c.guards * 4)
            roll = hash_u64(self.seed, "caravan-risk", c.uid) % 100
            if roll < effective_danger:
                caravan_orders.broken(self,c,minute)
                c.status = "lost"
                if route:
                    route.danger = min(100, route.danger + 4)
                self.history.record("caravan_lost", f"A caravan from {origin.name if origin else c.origin} was lost on the road to {dest.name}.", minute, dest.region_x, dest.region_y, [c.uid], salience=45)
                continue
            if route:
                route.traffic += 1
                route.danger = max(0, route.danger - 1)
            c.status = "arrived"
            if c.leader:
                self.freight.arrive(c, route, minute)
                continue
            caravan_orders.arrive(self,c,dest,minute)
            if c.returning:
                self.freight._move(c.goods, c.uid, dest.uid, minute)
                for good, qty in c.goods.items():
                    dest.stocks[good] = dest.stocks.get(good, 0) + qty
                self.history.record("caravan_return", f"Unsold cargo returned to {dest.name}.",
                                    minute, dest.region_x, dest.region_y, [c.uid, dest.uid], salience=8)
                continue
            # Prices and cash can change in transit. Settle whole units, with
            # only the sold portion remaining in the completed trip record.
            paid, sold, unsold = 0, {}, {}
            for good, qty in sorted(c.goods.items()):
                price = self._import_price(dest, good)
                count = min(qty, max(0, dest.wealth - paid) // price)
                if count:
                    sold[good] = count
                    dest.stocks[good] = dest.stocks.get(good, 0) + count
                    paid += count * price
                if count < qty:
                    unsold[good] = qty - count
            self.freight._move(sold, c.uid, dest.uid, minute)
            if unsold:
                self._return_unsold(c, origin, dest, unsold, minute)
            c.goods = sold
            if not paid:
                continue
            dest.wealth -= paid
            toll=0
            if route and route.physical_route_id and self.route_planner is not None and int(getattr(self.route_planner,"version",0))>=4:
                requested_toll=min(paid,max(0,int(getattr(route,"toll_copper",0))))
                payer_faction=getattr(origin,"faction_id","") if origin is not None else ""
                toll=self.route_planner.collect_toll(route.physical_route_id,requested_toll,payer_faction)
            if origin:
                origin.wealth += max(0,paid-toll)
            c.wealth = max(0,paid-toll)
            c.toll_paid = int(getattr(c,"toll_paid",0))+toll
            toll_note=f"; {toll}c paid in road tolls" if toll else ""
            self.history.record("trade", f"A caravan reached {dest.name}; cargo sold for {paid}c{toll_note}.", minute, dest.region_x, dest.region_y, [c.uid,dest.uid], salience=12)
        # Completed caravan objects are transient logistics state. Their causal
        # outcome already lives in route traffic, settlement ledgers and history.
        if self.state.cargo:
            from .hauling import release_freight
            release_freight(self.state)
        cutoff=minute-30*1440
        for uid,c in list(self.state.caravans.items()):
            if c.status!="traveling" and c.arrive_minute<cutoff:
                self.state.caravans.pop(uid,None)
                self.state.meal_grades.pop(uid,None)
        self.freight.reindex()
        self.update_prices()

    def trade_price(self, settlement_id: str, item_id: str, buy: bool) -> int:
        s = self.state.settlements[settlement_id]
        p = self._import_price(s, item_id)
        return max(1, (p * 115)//100 if buy else (p * 85)//100)


    def record_transaction(
        self,
        settlement_id: str,
        kind: str,
        actor_uid: str,
        counterparty_uid: str,
        *,
        copper_value: int,
        minute: int,
        offered: dict[str,int] | None = None,
        requested: dict[str,int] | None = None,
    ) -> MarketTransactionState:
        town=self.state.settlements[settlement_id]
        self.ensure_currency(town)
        uid=self.state.uid("market")
        row=MarketTransactionState(
            uid=uid,settlement_id=settlement_id,kind=str(kind),
            actor_uid=str(actor_uid),counterparty_uid=str(counterparty_uid),
            currency_id=town.currency_id,copper_value=max(0,int(copper_value)),
            minute=int(minute),offered=dict(offered or {}),requested=dict(requested or {}),
        )
        self.state.market_transactions[uid]=row
        if row.copper_value and (row.offered or row.requested):
            from worldseed.systems.market_work import queue_handling
            queue_handling(town, row)
        if len(self.state.market_transactions)>400:
            oldest=sorted(
                self.state.market_transactions.values(),
                key=lambda x:(x.minute,x.uid),
            )[:-400]
            for old in oldest:
                self.state.market_transactions.pop(old.uid,None)
        return row

    def currency_quote(self, settlement_id: str, copper_value: int) -> tuple[str,int]:
        town=self.state.settlements[settlement_id];self.ensure_currency(town)
        units=max(1,(max(0,int(copper_value))*100 + town.currency_value-1)//max(1,town.currency_value))
        return town.currency_name,units

    def barter_value(self, settlement_id: str, goods: dict[str,int], *, offered: bool) -> int:
        town=self.state.settlements[settlement_id]
        total=0
        for item_id,qty in goods.items():
            if qty<=0:continue
            total += self.trade_price(settlement_id,item_id,buy=not offered)*int(qty)
        return total

    def barter_balance(self, settlement_id: str, offered: dict[str,int], requested: dict[str,int]) -> int:
        return self.barter_value(settlement_id,offered,offered=True)-self.barter_value(settlement_id,requested,offered=False)

    def record_theft(
        self,
        settlement_id: str,
        thief_uid: str,
        victim_uid: str,
        item_id: str,
        quantity: int,
        minute: int,
        *,
        witnessed: bool,
        property_id: str = "",
        source_kind: str = "",
        witness_uids=(),
    ) -> TheftRecordState:
        qty=max(1,int(quantity))
        value=max(1,self.trade_price(settlement_id,item_id,buy=True)*qty)
        uid=self.state.uid("theft")
        row=TheftRecordState(
            uid,settlement_id,thief_uid,victim_uid,item_id,qty,value,int(minute),
            bool(witnessed),False,str(property_id),str(source_kind),
            sorted({str(value) for value in witness_uids if value}),
        )
        self.state.theft_records[uid]=row
        self.record_transaction(
            settlement_id,"theft",thief_uid,victim_uid or settlement_id,
            copper_value=value,minute=minute,offered={},requested={item_id:qty},
        )
        thief=self.state.npcs.get(thief_uid);victim=self.state.npcs.get(victim_uid)
        if thief is not None:
            thief.memories.append({"minute":int(minute),"type":"theft","subject":victim_uid or settlement_id,"salience":20,"valence":-10})
            thief.memories=thief.memories[-40:]
        if thief_uid == "player":
            # The confrontation resolves liability. Keep the physical theft record
            # as evidence without allowing the daily court to levy a second fine.
            row.resolved = True
            return row
        if witnessed and victim is not None:
            rel=victim.relationships.setdefault(thief_uid,{"affection":0,"trust":0,"fear":0,"respect":0,"obligation":0,"familiarity":0})
            rel["trust"]=max(-100,rel["trust"]-25);rel["affection"]=max(-100,rel["affection"]-12)
            rel["familiarity"]=min(100,rel["familiarity"]+8)
        for witness_uid in row.witness_uids:
            witness=self.state.npcs.get(witness_uid)
            if witness is None:
                continue
            rel=witness.relationships.setdefault(thief_uid,{"affection":0,"trust":0,"fear":0,"respect":0,"obligation":0,"familiarity":0})
            rel["trust"]=max(-100,int(rel.get("trust",0))-15)
            rel["respect"]=max(-100,int(rel.get("respect",0))-8)
            rel["familiarity"]=min(100,int(rel.get("familiarity",0))+6)
        return row

    def npc_steal_food(self, npc, town, minute: int) -> bool:
        foods=[iid for iid in ("core:wheat","core:turnip","core:meat") if town.stocks.get(iid,0)>0]
        if not foods:return False
        item=min(foods,key=lambda iid:(self.trade_price(town.uid,iid,buy=True),iid))
        town.stocks[item]-=1
        guards=sum(1 for n in self.state.npcs.values() if n.alive and n.settlement_id==town.uid and n.occupation=="guard")
        witnessed=(hash_u64(self.seed,"npc-theft-witness",npc.uid,minute//60)%100)<min(90,20+guards*18)
        self.record_theft(town.uid,npc.uid,town.uid,item,1,minute,witnessed=witnessed)
        if npc.metabolism:
            from worldseed.systems.npc_metabolism import eat
            eat(npc, self.registry, {item: 1}, minute)
        else:
            npc.hunger=max(0,npc.hunger-40)
        npc.needs["safety"]=min(100,npc.needs.get("safety",0)+(35 if witnessed else 10))
        return True
