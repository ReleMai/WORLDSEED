from __future__ import annotations

from worldseed.systems.npc_metabolism import work_minutes
from worldseed.systems import careers, npc_progression

from worldseed.systems.crafting_ingredients import resolve_recipe_inputs

from worldseed.core.coords import ChunkKey, WorldPos, chunk_origin, split_world
from worldseed.core.rng import hash_u64
from worldseed.systems.activities import ActivityAffordance
from contextlib import contextmanager
from worldseed.systems.professions_supply import LaborQuotes, WorkshopSupply
from worldseed.systems import npc_water, workshop_accounts
from worldseed.systems import outdoor_trades
from worldseed.systems.trauma import impairment
from worldseed.systems.state import GroundPile, pos_key
from worldseed.systems.workshops import STATION_PIECE_ALIASES


class SettlementProfessionSystem:
    """Exact extraction and authored crafting over real cargo and workplaces.

    Named workers replace their aggregate labor slot. Recipe-backed processes
    enter this shared loop from content, without another hardcoded process list.
    """

    PROCESS_IDS = {
        "lumberjack": {"core:logging"},
        "farmer": {"core:field_wheat", "core:field_turnip", "core:field_beans", "core:field_corn", "core:field_pumpkin"},
        "smith": {"core:iron_smelt", "core:iron_smelt_charcoal"},
        "coal_man": {"core:charcoal_burn"},
        "carpenter": {"core:woodcraft"},
        "cook": {"core:hearth_roast"},
        "miller": {"core:grain_milling"},
        "baker": {"core:bread_baking"},
        "butcher": {"core:butcher_portions"},
        "fisher": {"core:fish_smoking"},
        "weaver": {"core:cloth_weaving"},
        "tanner": {"core:leather_tanning"},
        "healer": {"core:town_tonic", "core:town_soap"},
        "brewer": {"core:small_ale_brewing"},
        "potter": {"core:pottery_work"},
        "mason": {"core:masonry_work"},
    }
    SKILLS = {
        "lumberjack": ("woodcutting", "forestry", "hauling"),
        "farmer": ("farming", "soilcraft", "hauling"),
        "smith": ("smithing", "metallurgy", "hauling"),
        "coal_man": ("charcoal_burning", "woodcutting", "hauling"),
        "carpenter": ("carpentry", "joinery", "hauling"),
        "cook": ("cooking", "hearthcraft", "hauling"),
        "miller": ("milling", "graincraft", "hauling"),
        "baker": ("baking", "cooking", "hauling"),
        "butcher": ("butchery", "hunting", "hauling"),
        "fisher": ("fishcraft", "preservation", "hauling"),
        "weaver": ("weaving", "textiles", "hauling"),
        "tanner": ("tanning", "leatherwork", "hauling"),
        "healer": ("medicine", "herbalism", "hauling"),
        "brewer": ("brewing", "fermentation", "hauling"),
        "potter": ("pottery", "kilncraft", "hauling"),
        "mason": ("masonry", "stonecutting", "hauling"),
        "miner": ("mining", "stonecraft", "hauling"),
        "hunter": ("hunting", "survival", "hauling"),
        "herder": ("husbandry", "survival", "hauling"),
        "scholar": ("scholarship", "crafting", "hauling"),
    }
    OUTPUT_TAGS = {
        "lumberjack": {"core:wood", "core:bark", "core:stout_branch"},
        "farmer": {"core:wheat", "core:turnip", *outdoor_trades.PEN_GOODS},
        "smith": {"core:iron_bloom"},
        "coal_man": {"core:charcoal"},
        "carpenter": {"core:wooden_bowl"},
        "cook": {"core:cooked_meat"},
        "miller": {"core:flour"},
        "baker": {"core:bread"},
        "butcher": {"core:meat", "core:animal_fat"},
        "fisher": {"core:smoked_fish"},
        "weaver": {"core:woven_cloth"},
        "tanner": {"core:leather"},
        "healer": {"core:herbal_tonic", "core:soap"},
        "brewer": {"core:small_ale"},
        "potter": {"core:clay_pot"},
        "mason": {"core:dressed_stone"},
    }
    WORKSHOP_TAGS = {
        "carpenter": ("carpentry", "workshop", "hand_carving"),
        "cook": ("cooking", "hearth", "kitchen", "oven"),
        "miller": ("milling",),
        "baker": ("oven", "kitchen"),
        "butcher": ("butchery",),
        "fisher": ("smoking", "fish"),
        "weaver": ("loom", "textile"),
        "tanner": ("tanning",),
        "healer": ("healing",),
        "brewer": ("brewing",),
        "potter": ("pottery",),
        "mason": ("masonry", "quarry"),
    }
    # Secondary occupations must not make every field job a paid workshop.
    PROCESS_FIXTURES = {
        "core:seed_saving": ("drying", "shed", "grain", "cellar"),
        "core:parchment_making": ("writing", "desk"),
    }
    WORKSHOP_DURATION = {
        "carpenter": 35, "cook": 25, "miller": 30, "baker": 45,
        "butcher": 30, "fisher": 50, "weaver": 55, "tanner": 70,
        "healer": 35, "brewer": 65, "potter": 50, "mason": 45,
    }

    def __init__(self, state, registry, seed: bytes, world, physicalization, activities, goods, resources):
        self.state=state
        self.registry=registry
        self.seed=seed or b""
        self.world=world
        self.physicalization=physicalization
        self.activities=activities
        self.goods=goods
        self.storage_access=None
        self.commerce=None
        self.resources=resources
        self.salvaging=None
        self.fishing=None
        self.ecology=None
        self._labor_quotes = None
        self._commercial_orders = tuple(p for p in getattr(registry, "settlement_processes", {}).values()
                                        if getattr(p, "named_only", False))

    # ---------- shared profession identity / progression ----------

    def ensure_profile(self, npc) -> None:
        names=self.SKILLS.get(str(npc.occupation))
        if not names:return
        age_bonus=max(0,min(3,(int(npc.age)-18)//12))
        for index,name in enumerate(names):
            base=1+age_bonus+(1 if index==0 else 0)+int(hash_u64(self.seed,"profession-skill",npc.uid,name)%3)
            npc.skills.setdefault(name,min(10,max(1,base)))
            npc.skill_xp.setdefault(name,0)
        npc.skills.setdefault("salvaging",1)
        npc.skill_xp.setdefault("salvaging",0)

    def _gain_xp(self,npc,skill:str,amount:int)->None:
        self.ensure_profile(npc)
        level=max(0,int(npc.skills.get(skill,0)))
        xp=max(0,int(npc.skill_xp.get(skill,0)))+npc_progression.training(npc, skill, max(0,int(amount)))
        while level<10 and xp>=70+level*28:
            xp-=70+level*28
            level+=1
        npc.skills[skill]=level
        npc.skill_xp[skill]=xp

    def has_active_work(self,npc)->bool:
        return any(bool(task.get("profession_task")) for task in npc.tasks)

    @staticmethod
    def is_physical_task(task:dict)->bool:
        return bool(task.get("profession_task"))

    def _process_for(self,npc,minute:int):
        if npc.work_assignment_day!=int(minute)//1440:
            return None
        process_id=str(npc.assigned_process_id or "")
        proc=self.registry.settlement_processes.get(process_id)
        return proc if proc is not None and proc.occupation==npc.occupation and self._supports_process(proc) else None

    def _supports_process(self,proc)->bool:
        if proc.id in outdoor_trades.JOBS:
            return proc.occupation == outdoor_trades.JOBS[proc.id][0]
        if proc.id in self.PROCESS_FIXTURES:
            return True
        recipe=self._process_recipe(proc)
        if proc.id=="core:draw_settlement_water":return proc.occupation=="farmer"
        if getattr(proc,"named_only",False) and not recipe:
            return bool(proc.station and proc.occupation in self.WORKSHOP_TAGS)
        if proc.id in self.PROCESS_IDS.get(str(proc.occupation),set()):return True
        if proc.occupation=="farmer" and proc.id.startswith("core:field_"):
            return any(crop.harvest_item==proc.priority_good for crop in self.registry.crops.values())
        recipe_id=str(getattr(proc,"recipe_id","") or "")
        recipe=self.registry.recipes.get(recipe_id)
        return bool(recipe is not None and proc.occupation in self.SKILLS
                    and proc.inputs==recipe.inputs and proc.outputs==recipe.outputs)

    def _process_recipe(self,proc):
        return self.registry.recipes.get(str(getattr(proc,"recipe_id","") or ""))

    @staticmethod
    def _station_ids(skeleton, station):
        return {p.uid for p in skeleton.pieces if STATION_PIECE_ALIASES.get(p.piece_id) == station}

    @contextmanager
    def labor_quotes(self, town):
        previous = self._labor_quotes
        self._labor_quotes = LaborQuotes(self, town)
        try:
            yield
        finally:
            self._labor_quotes = previous

    def _station_rows(self,npc,town,proc):
        if proc.id in self.PROCESS_FIXTURES and proc.knowledge and proc.knowledge not in town.knowledge:
            return []
        quotes = self._labor_quotes
        if quotes is not None and quotes.town is town:
            key = npc.workplace_id, npc.occupation
            if key not in quotes.sites:
                quotes.sites[key] = self.activities.work_affordances(npc, town)
            rows = quotes.sites[key]
        else:
            rows=self.activities.work_affordances(npc,town)
        if proc.id != "core:woodcraft":
            rows=[row for row in rows if "hand_carving" not in row.tags]
        if not rows:
            return []
        lookup=getattr(self.physicalization,"structure_by_id",None)
        structure=lookup(npc.workplace_id) if callable(lookup) else None
        if structure is not None and structure.destroyed:return []
        recipe=self._process_recipe(proc)
        station=getattr(proc,"station",None) or (recipe.station if recipe else None)
        if not recipe and not station:
            tags = self.PROCESS_FIXTURES.get(proc.id)
            if not tags:
                tags = ("forge",) if npc.occupation == "smith" else self.WORKSHOP_TAGS.get(npc.occupation)
            return [row for row in rows if not tags or set(tags).intersection(row.tags)]
        if station:
            skeleton=self.physicalization.skeleton_for(town.uid)
            if quotes is not None and quotes.town is town:
                if station not in quotes.stations:
                    quotes.stations[station] = self._station_ids(skeleton, station)
                ids = quotes.stations[station]
            else:
                ids=self._station_ids(skeleton, station)
            return [row for row in rows if row.target_uid in ids]
        # Handwork still happens at an actual tool shed or work fixture, never
        # beside an unrelated fence, private house or decorative stockpile.
        return [row for row in rows if "station" in row.tags or "tools" in row.tags]

    def supports_physical_work(self,npc,town)->bool:
        occ=str(npc.occupation)
        if occ not in self.SKILLS or self.physicalization is None:
            return False
        skeleton=self.physicalization.skeleton_for(town.uid)
        if skeleton is None or not npc.workplace_id:
            return False
        proc=self.registry.settlement_processes.get(str(npc.assigned_process_id or ""))
        if proc is None or not self._supports_process(proc):return False
        if proc.id in outdoor_trades.JOBS:
            return outdoor_trades.supports(self, npc, town, proc)
        if proc.id=="core:draw_settlement_water":return self._water_station(npc,town) is not None
        if occ=="farmer" and proc.id.startswith("core:field_"):
            return any(parcel.kind=="farm" for parcel in skeleton.parcels)
        if occ=="lumberjack" and proc.id=="core:logging":
            return self.resources is not None
        return bool(self._station_rows(npc,town,proc))

    def abstract_worker_claim(self,town,proc,day:int,available_workers:int)->int:
        if not self._supports_process(proc) or available_workers<=0:
            return 0
        reservation=self.state.labor_reservations.get(f"labor:{town.uid}:{proc.id}")
        if reservation is None or not reservation.active or reservation.assigned_day!=int(day):
            return 0
        exact=0
        for uid in sorted(reservation.representative_uids):
            npc=self.state.npcs.get(uid)
            if npc is None or not npc.alive or npc.occupation!=proc.occupation or npc.assigned_process_id!=proc.id:
                continue
            if self.supports_physical_work(npc,town):
                exact+=1
        return min(max(0,int(available_workers)),exact*max(1,int(proc.workers)))

    # ---------- storage / cargo authority ----------

    def _containers(self,town_uid:str):
        return sorted(
            (c for c in self.state.containers.values() if c.settlement_id==str(town_uid)
             and (not c.interior_space_id or self.storage_access is not None)),
            key=lambda c:c.uid,
        )

    def _work_storage(self,npc,town):
        if self.storage_access is not None:
            proc=self.registry.settlement_processes.get(npc.assigned_process_id)
            return self.storage_access.property_storage(npc,npc.workplace_id,proc.outputs if proc else ())
        rows=[
            c for c in self._containers(town.uid)
            if c.property_id==str(npc.workplace_id)
        ]
        if rows:return rows[0]
        # A valid exact profession must have a physical destination. Do not
        # invent a detached hidden store when property storage has not materialized.
        return None

    def _use_position(self,container)->WorldPos:
        rows=[]
        for dx,dy in ((0,-1),(-1,0),(1,0),(0,1)):
            pos=WorldPos(int(container.x)+dx,int(container.y)+dy,int(container.z))
            if not self.world.is_passable(pos):continue
            if self.physicalization is not None and not self.physicalization.passable(pos,True):continue
            rows.append((pos.y,pos.x,pos))
        return min(rows,key=lambda r:r[:2])[2] if rows else WorldPos(int(container.x),int(container.y),int(container.z))

    def _move(self,pos:WorldPos,**meta)->dict:
        return {
            "kind":"move","x":int(pos.x),"y":int(pos.y),"z":int(pos.z),
            "exact":True,"physical_path":True,"profession_task":True,**meta,
        }

    def _ensure_input_sources(self,npc,town,storage,inputs:dict[str,int],minute:int):
        needed={iid:max(0,int(qty)-int(npc.inventory.get(iid,0))) for iid,qty in inputs.items()}
        sources=[]
        # Compatibility for isolated systems: owned stores only, never free
        # settlement stock or a neighbour's private household supplies.
        for container in self._containers(town.uid):
            if container.property_id not in {npc.home_id,npc.workplace_id}:continue
            take={iid:min(qty,max(0,int(container.items.get(iid,0)))) for iid,qty in needed.items() if qty>0}
            take={iid:qty for iid,qty in take.items() if qty>0}
            if take:sources.append((container,take))
            for iid,qty in take.items():needed[iid]-=qty
        return None if any(qty>0 for qty in needed.values()) else sources

    def _output_storage(self,npc,town):
        proc=self.registry.settlement_processes.get(npc.assigned_process_id)
        if getattr(proc,"named_only",False) or npc.occupation == "coal_man":
            # Commercial oven batches and the smith's fuel belong in the
            # shared workshop store, outside the worker's household reserve.
            store=self._work_storage(npc,town)
            if store:return store
        home=self.storage_access.home_storage(npc,proc.outputs if proc else ()) if self.storage_access is not None else None
        return home or self._work_storage(npc,town)

    def _deposit_tasks(self,npc,storage,items,process_id):
        if self.storage_access is not None:
            return self.storage_access.transfer_tasks(npc,storage,'profession_deposit',list(items),process_id=process_id)
        return [self._move(self._use_position(storage),process_id=process_id),
                dict(kind='perform',action='profession_deposit',profession_task=True,
                     container_uid=storage.uid,items=list(items),process_id=process_id)]

    def _withdraw_tasks(self,npc,town,storage,inputs,minute,process_id):
        if self.commerce is not None:
            tasks = self.commerce.plan_inputs(npc,town,inputs,minute)
            proc = self.registry.settlement_processes.get(process_id)
            if (proc and npc.occupation == proc.occupation
                    and (npc.occupation in self.WORKSHOP_TAGS or npc.occupation == "smith"
                         or proc.id in self.PROCESS_FIXTURES)):
                for task in tasks or ():
                    if task.get("action") == "commerce_buy":
                        task.update(workshop_site=npc.workplace_id, process_id=process_id)
            return tasks
        sources=self._ensure_input_sources(npc,town,storage,inputs,minute)
        if sources is None:return None
        tasks=[]
        for container,items in sources:
            if self.storage_access is not None:
                tasks.extend(self.storage_access.transfer_tasks(npc,container,'profession_withdraw',dict(items),process_id=process_id))
                continue
            tasks.append(self._move(self._use_position(container),process_id=process_id))
            tasks.append({
                "kind":"perform","action":"profession_withdraw","profession_task":True,
                "container_uid":container.uid,"items":dict(items),"process_id":process_id,
            })
        return tasks

    def withdraw(self,npc,town,task:dict,minute:int)->bool:
        container=next((c for c in self.state.containers.values() if c.uid==task.get("container_uid")),None)
        if container is None or container.property_id not in {npc.home_id,npc.workplace_id}:return False
        if self.storage_access is not None:
            if not self.storage_access.in_reach(npc,container):return False
        elif max(abs(int(npc.x)-int(container.x)),abs(int(npc.y)-int(container.y)),abs(int(npc.z)-int(container.z)))>1:
            return False
        row=self.goods.withdraw(
            npc,container,minute,items=dict(task.get("items") or {}),
            source_kind="profession_input",source_uid=str(task.get("process_id","")),
            metadata={"profession":npc.occupation},
        )
        return row is not None or all(
            int(npc.inventory.get(iid,0))>=int(qty)
            for iid,qty in (task.get("items") or {}).items()
        )

    def deposit(self,npc,town,task:dict,minute:int)->bool:
        container=next((c for c in self.state.containers.values() if c.uid==task.get("container_uid")),None)
        if container is None or container.property_id not in {npc.home_id,npc.workplace_id}:return False
        if self.storage_access is not None:
            if not self.storage_access.in_reach(npc,container):return False
        elif max(abs(int(npc.x)-int(container.x)),abs(int(npc.y)-int(container.y)),abs(int(npc.z)-int(container.z)))>1:
            return False
        requested={
            iid:int(npc.inventory.get(iid,0))
            for iid in task.get("items",[])
            if int(npc.inventory.get(iid,0))>0
        }
        if not requested:return True
        row=self.goods.deposit(
            npc,container,minute,items=requested,
            source_kind="profession_output",source_uid=str(task.get("process_id","")),
            metadata={"profession":npc.occupation},
        )
        if row is not None and self.commerce is not None:
            self.commerce.after_deposit(npc,town,container,requested,minute)
        return row is not None

    # ---------- physical workshop professions ----------

    def review_workshop(self, npc, town, day):
        if (self.commerce is None or not npc.workplace_id or self.physicalization is None
                or (npc.occupation not in self.WORKSHOP_TAGS and npc.occupation != "smith")
                or self.physicalization.skeleton_for(town.uid) is None):
            return
        if npc.workshop_days or npc.assigned_process_id:
            row = workshop_accounts.open_day(npc, day)
            if not row["batches"] and row["reason"] in {"", "no order"}:
                row["reason"] = "" if npc.assigned_process_id else self._order_constraint(npc, town, day)

    def _order_constraint(self, npc, town, day):
        """Explain unfilled commercial orders from that morning's actual quotes."""
        causes = set()
        for proc in self._commercial_orders:
            if proc.occupation != npc.occupation:
                continue
            priority, reason = workshop_accounts.quote_order(
                self.commerce, npc, town, proc, proc.inputs, day * 1440, self._minutes(npc, proc))
            if priority:
                if self.can_supply_process(npc, town, proc, allow_salvage=False):
                    return "no order"  # Labor allocated elsewhere.
                reason = "inputs unavailable"
            causes.add(reason)
        if "low margin" in causes and "inputs unavailable" in causes:
            return "low margin or missing inputs"
        return next(iter(causes)) if len(causes) == 1 else "no order"

    def _batch(self, proc, requirements):
        recipe = self._process_recipe(proc)
        if recipe and recipe.input_tags:
            return resolve_recipe_inputs(recipe, requirements, self.registry)
        return dict(proc.inputs)

    def _minutes(self, npc, proc):
        recipe = self._process_recipe(proc)
        if npc.occupation == "smith" and not recipe:
            duration = careers.craft_minutes(npc, 45)
            return work_minutes(npc, duration + (duration * impairment(npc.wounds, "arms") + 99) // 100)
        primary = self.SKILLS[npc.occupation][0]
        name = proc.skill or (recipe.skill if recipe else "") or primary
        skill = npc.skills.get(name, npc.skills.get(primary, 1))
        skill += npc_progression.proficiency(npc, npc_progression.discipline(npc))
        base = max(15, proc.minutes or (recipe.minutes if recipe else 0)
                   or self.WORKSHOP_DURATION.get(npc.occupation, 35))
        duration = careers.craft_minutes(npc, base - skill * 2)
        return work_minutes(npc, duration + (duration * impairment(npc.wounds, "arms") + 99) // 100)

    @staticmethod
    def _idle(npc, minute, reason):
        workshop_accounts.open_day(npc, minute // 1440)["reason"] = reason
        npc.routine_phase = "workshop_idle"
        return []

    def _choose_station(self,npc,town,minute:int,tags:tuple[str,...],exclude:set[str]|None=None,proc=None):
        exclude=exclude or set()
        rows=[
            a for a in (self._station_rows(npc,town,proc) if proc else self.activities.work_affordances(npc,town))
            if a.target_uid not in exclude and (not tags or set(tags)&set(a.tags))
        ]
        for affordance in self._station_order(npc, rows):
            if not self.activities._occupied(affordance,minute,npc.uid):
                return affordance
        return None

    @staticmethod
    def _station_order(npc, rows):
        return sorted(rows, key=lambda a: (
            abs(int(npc.x) - a.use_x) + abs(int(npc.y) - a.use_y),
            -a.work_bonus, a.target_uid,
        ))

    def _recipe_requirements(self,npc,town,proc,owned_containers=None,*,supply=None):
        recipe=self._process_recipe(proc)
        if recipe is None:return dict(proc.inputs)  # Legacy exact jobs avoid irrelevant store scans.
        if recipe.knowledge and recipe.knowledge not in town.knowledge:return None
        if supply is None:
            own = owned_containers
            if own is None:
                own = self.storage_access.own_storages(npc,town) if self.storage_access else self._containers(town.uid)
            quotes = self._labor_quotes
            if quotes is not None and quotes.town is town:
                supply = quotes.supply(npc, own)
            else:
                supply = WorkshopSupply(self.registry, npc, own, town.stocks if self.commerce is not None else None)
        return supply.requirements(proc, recipe)

    def local_work_priority(self, npc, town, proc, owned_containers, minute):
        """Rank physically ready work without preparing a building or reserving a station."""
        if not npc.workplace_id or not owned_containers or self.physicalization is None:
            return 0
        if self.physicalization.skeleton_for(town.uid) is None:
            return 0
        if proc.id in outdoor_trades.JOBS and proc.occupation in {"herder", "fisher", "hunter"}:
            return int(outdoor_trades.supports(self, npc, town, proc))
        if proc.occupation == "farmer" and proc.id not in self.PROCESS_FIXTURES:
            return self.farm_work_priority(npc, town, proc, owned_containers, minute=minute)
        if proc.id == "core:logging" and self.resources is not None:
            # Small villages can round forestry down to zero. A real camp,
            # worker and space for the harvest justify borrowing one free slot.
            lookup = getattr(self.physicalization, "structure_by_id", None)
            site = lookup(npc.workplace_id) if callable(lookup) else None
            return int(bool(site and not site.destroyed and site.function == "logging_camp"
                            and any(self.goods.container_fit(c, "core:wood") for c in owned_containers)))
        if proc.id == "core:charcoal_burn":
            return int(bool(self._station_rows(npc,town,proc)))
        if (proc.occupation not in self.WORKSHOP_TAGS and proc.occupation != "smith"
                and proc.id not in self.PROCESS_FIXTURES):
            return 0
        if not any(self.goods.container_fit(store, iid) for store in owned_containers for iid in proc.outputs):
            return 0
        # Scarce labor goes first to a batch whose materials exist already.
        # Salvage jobs remain eligible through the normal shortage scoring.
        if not self.can_supply_process(npc, town, proc, owned_containers, allow_salvage=False):
            return 0
        if self.commerce is not None:
            # Only consumed inputs belong in replacement cost. Catalysts and
            # retained tools may still need to be purchased on the first trip.
            requirements = self._recipe_requirements(npc, town, proc, owned_containers)
            batch = self._batch(proc, requirements)
            if batch is None:
                return 0
            owned = all(npc.inventory.get(i, 0) + sum(c.items.get(i, 0) for c in owned_containers) >= q
                        for i, q in requirements.items())
            price_priority = workshop_accounts.quote_order(
                self.commerce, npc, town, proc, batch, minute, self._minutes(npc, proc), owned=owned)[0]
            # A speculative price spread must not leave an entire harvest
            # standing or take the sole farmer away from urgent field care.
            return min(1,price_priority) if proc.id == "core:seed_saving" else price_priority
        return 1

    def can_supply_process(self,npc,town,proc,owned_containers=None,*,allow_salvage=True)->bool:
        """Read-only labor selection: owned supplies or affordable real recovery."""
        if npc.occupation!=proc.occupation or not self._supports_process(proc):return False
        own_containers=(owned_containers if owned_containers is not None else self._containers(town.uid))
        own_containers=[container for container in own_containers
                        if container.property_id in {npc.home_id,npc.workplace_id}
                        and (not container.interior_space_id or self.storage_access is not None)]
        # Inspect actual plan cells only after checking materials. Neither
        # planning mode can claim an inaccessible or destroyed workstation.
        return (self._materials_available(npc, town, proc, own_containers, allow_salvage)
                and bool(self._station_rows(npc, town, proc)))

    def _materials_available(self, npc, town, proc, own_containers, allow_salvage):
        """Check carrying, purchase and recovery feasibility without spending."""
        requirements=self._recipe_requirements(npc,town,proc,own_containers)
        if requirements is None:return False
        if not allow_salvage:
            # A real worker must carry the entire batch to the fixture,
            # including tools and any goods already in their pack.
            mass, volume = self.goods.inventory_load(npc)
            capacity_mass, capacity_volume = self.goods.carry_capacity(npc)
            for iid, qty in requirements.items():
                take = max(0, qty - npc.inventory.get(iid, 0))
                item = self.registry.items[iid]
                mass += take * item.mass_g
                volume += take * item.volume_ml
            if mass > capacity_mass or volume > capacity_volume:
                return False
        quotes = self._labor_quotes
        if quotes is not None and quotes.town is town:
            own = quotes.supply(npc, own_containers).owned
            budget = quotes.budget(npc) if self.commerce else max(0, int(npc.wealth))
        else:
            quotes = None
            own=dict(npc.inventory)
            for container in own_containers:
                for iid,qty in container.items.items():own[iid]=own.get(iid,0)+max(0,int(qty))
            budget=self.commerce.input_budget(npc,town) if self.commerce else max(0,int(npc.wealth))
        for iid,qty in requirements.items():
            deficit=max(0,int(qty)-int(own.get(iid,0)))
            if not deficit:continue
            if self.commerce and town.stocks.get(iid,0)>=deficit:
                price = quotes.price(iid) if quotes else self.commerce.economy.trade_price(town.uid,iid,True)
                if budget>=price*deficit:
                    budget-=price*deficit;continue
            if not allow_salvage or self.salvaging is None or (iid not in proc.inputs and not self._process_recipe(proc).input_tags):return False
            found=False
            choices = quotes.scraps.get(iid, ()) if quotes else sorted(getattr(self.registry,"salvage",{}).items())
            for scrap,definition in choices:
                yield_range=definition.yields.get(iid)
                if yield_range is None:continue
                if scrap in getattr(npc,"equipment",{}).values():continue
                count=(deficit+int(yield_range[0])-1)//int(yield_range[0])
                owned=max(0,int(own.get(scrap,0)))
                buy=max(0,count-owned)
                if buy and (self.commerce is None or town.stocks.get(scrap,0)<buy):continue
                cost = 0
                if buy:
                    price = quotes.price(scrap) if quotes else self.commerce.economy.trade_price(town.uid,scrap,True)
                    cost = price * buy
                if cost > budget or self._salvage_tool_bonus(npc,definition,scrap) is None:continue
                budget-=cost;found=True;break
            if not found:return False
        return True

    def _workshop_plan(self,npc,town,minute:int,proc):
        storage=self._output_storage(npc,town)
        if storage is None:return self._idle(npc, minute, "no storage")
        requirements=self._recipe_requirements(npc,town,proc)
        if requirements is None:return self._idle(npc, minute, "inputs unavailable")
        batch = self._batch(proc, requirements)
        if batch is None:return self._idle(npc, minute, "inputs unavailable")
        withdraw=self._withdraw_tasks(npc,town,storage,requirements,minute,proc.id)
        duration = self._minutes(npc, proc)
        support = workshop_accounts.prepared_shift(npc, minute)
        if support:
            duration = max(10, duration - min(60, duration // 3))
        if self.commerce is not None:
            purchase = next((t for t in withdraw or () if t.get("action") == "commerce_buy"), None)
            priority, reason = workshop_accounts.quote_order(
                self.commerce, npc, town, proc, batch, minute, duration,
                owned=withdraw is not None and purchase is None)
            if not priority:
                return self._idle(npc, minute, reason)
            if purchase:
                purchase.update(workshop_quote=batch, workshop_minutes=duration)
            elif (book := workshop_accounts.workshop_summary(npc, minute)) and book["today"]:
                if self.commerce.input_budget(npc, town) < 1:
                    return self._idle(npc, minute, "fixture fee")
        if withdraw is None:
            return self._salvage_plan(npc,town,minute,proc) or self._idle(npc, minute, "inputs unavailable")

        if npc.occupation=="smith" and not self._process_recipe(proc):
            first=self._choose_station(npc,town,minute,("forge",))
            if first is None:return []
            heat_minutes = duration * 25 // 45
            heat=self.activities.reserve(npc,first,minute,duration_minutes=heat_minutes,lease_minutes=300,phase="heat")
            if heat is None:return []
            tasks=withdraw+self.activities._tasks_for(heat,"smith_heat")
            second=self._choose_station(npc,town,minute,("anvil",),{first.target_uid})
            if second is not None:
                shape=self.activities.reserve(npc,second,minute,duration_minutes=duration-heat_minutes,lease_minutes=300,phase="shape")
                if shape is not None:
                    tasks+=self.activities._tasks_for(shape,"smith_shape")
            final_reservation=next(
                (t.get("reservation_uid") for t in reversed(tasks) if t.get("kind")=="activity"),""
            )
        else:
            recipe=self._process_recipe(proc)
            tags=() if recipe or getattr(proc,"named_only",False) else self.WORKSHOP_TAGS.get(str(npc.occupation),("workshop",))
            tags=self.PROCESS_FIXTURES.get(proc.id,tags)
            station=self._choose_station(npc,town,minute,tags,proc=proc)
            if station is None:return []
            skill_name=(getattr(proc,"skill","") or (recipe.skill if recipe else "")
                        or self.SKILLS.get(str(npc.occupation),("crafting",))[0])
            npc.skills.setdefault(skill_name,npc.skills.get(self.SKILLS[str(npc.occupation)][0],1))
            npc.skill_xp.setdefault(skill_name,0)
            row=self.activities.reserve(npc,station,minute,duration_minutes=duration,lease_minutes=max(240,duration+120),phase="produce")
            if row is None:return []
            tasks=withdraw+self.activities._tasks_for(row,f"{npc.occupation}_work")
            final_reservation=row.uid

        # The last activity completion creates the process output in carried cargo.
        if support:
            # Preparation is spent when the shorter lease is actually booked.
            support["assisted"] = support.get("assisted", 0) + 1
        for task in reversed(tasks):
            if task.get("kind")=="activity" and task.get("reservation_uid")==final_reservation:
                task["on_complete"]="profession_process"
                task["profession_task"]=True
                task["process_id"]=proc.id
                task["inputs"]=dict(batch)
                task["outputs"]=dict(proc.outputs)
                task["workshop_minutes"]=sum(self.state.activity_reservations[t["reservation_uid"]].duration_minutes
                                              for t in tasks if t.get("kind")=="activity")
                task["assigned_day"]=int(npc.work_assignment_day)
                break
        for task in tasks:
            task["profession_task"]=True
            if task.get("kind")=="move":task["physical_path"]=True;task["exact"]=True
        tasks += self._deposit_tasks(npc,storage,proc.outputs,proc.id)
        return tasks

    def complete_process(self,npc,town,task:dict,minute:int)->bool:
        if self._production_completed(task):return False
        proc=self.registry.settlement_processes.get(str(task.get("process_id","") or ""))
        reservation=self.state.activity_reservations.get(str(task.get("reservation_uid","") or ""))
        if (proc is None or reservation is None or reservation.actor_uid!=npc.uid
                or reservation.settlement_id!=town.uid or proc.occupation!=npc.occupation
                or reservation.status=="cancelled"):return False
        if task.get("outputs")!=proc.outputs:return False
        recipe=self._process_recipe(proc) if proc else None
        if recipe is not None and recipe.input_tags:
            provided={str(i):int(n) for i,n in (task.get("inputs") or {}).items()}
            inventory=dict(provided)
            for iid,qty in recipe.catalysts.items():inventory[iid]=inventory.get(iid,0)+qty
            if resolve_recipe_inputs(recipe,inventory,self.registry)!=provided:return False
        elif task.get("inputs")!=proc.inputs:return False
        carving = "hand_carving" in reservation.metadata.get("tags", ())
        if recipe is not None or carving or getattr(proc,"named_only",False) or proc.id in self.PROCESS_FIXTURES:
            if reservation.status!="completed":return False
            if not any(row.target_uid==reservation.target_uid for row in self._station_rows(npc,town,proc)):return False
        if carving and (npc.uid in self.state.interior_actors or npc.z != reservation.z
                        or abs(npc.x-reservation.x)+abs(npc.y-reservation.y)>1):
            return False
        if recipe is not None:
            if recipe.knowledge and recipe.knowledge not in town.knowledge:return False
            if any(npc.inventory.get(iid,0)<qty for iid,qty in recipe.catalysts.items()):return False
            if self._salvage_tool_bonus(npc,recipe) is None:return False
        inputs={str(i):int(q) for i,q in (task.get("inputs") or {}).items()}
        if any(int(npc.inventory.get(iid,0))<qty for iid,qty in inputs.items()):
            return False
        if self.commerce is not None and not workshop_accounts.post_batch(
                self.commerce, npc, town, proc, inputs, minute, task.get("workshop_minutes", reservation.duration_minutes)):
            return False
        for iid,qty in inputs.items():
            left=int(npc.inventory.get(iid,0))-qty
            if left>0:npc.inventory[iid]=left
            else:npc.inventory.pop(iid,None)
        self._mark_production_completed(task)
        outputs={str(i):int(q) for i,q in (task.get("outputs") or {}).items()}
        from . import meal_quality, ore_quality
        feed = ore_quality.workshop_grade(self.state, npc.uid, inputs)
        ore_quality.consume_metal(self.state, npc.uid, inputs)
        meal_quality.move(self.state, inputs, npc.uid)
        kitchen = None
        if (self.commerce is not None and npc.occupation in ("cook", "baker", "fisher", "brewer")
                and any(self.registry.items[i].nutrition > 0 for i in outputs if i in self.registry.items)):
            from .maker_marks import grade
            kitchen = grade(self.commerce.economy, town, npc, reservation, proc, minute)
        carried = self._place_outputs(npc, outputs, meal_grade=kitchen, feed=feed, minute=minute)
        if self.commerce is not None:
            from .maker_marks import stamp
            stamp(self.commerce.economy, town, npc, reservation, proc, minute, carried)
        skills=self.SKILLS.get(str(npc.occupation),("crafting",))
        primary=skills[0] if skills else "crafting"
        self._gain_xp(npc,primary,18)
        skill=(getattr(proc,"skill","") if proc else "") or (recipe.skill if recipe else "")
        if skill and skill not in skills:self._gain_xp(npc,skill,18)
        if len(skills)>1:self._gain_xp(npc,skills[1],8)
        if len(skills)>2:self._gain_xp(npc,skills[2],4)
        if int(task.get("assigned_day",npc.work_assignment_day))==npc.work_assignment_day:
            npc.work_hours_today=min(24,int(npc.work_hours_today)+1)
        return True

    def _place_outputs(self,npc,outputs:dict[str,int], *, meal_grade=None, feed=None, minute=0)->dict[str,int]:
        from .ore_quality import workshop_output
        carried = {}
        for iid,qty in outputs.items():
            made=self.goods.add_to_actor(npc,iid,qty)
            carried[iid] = made
            if feed is not None:
                workshop_output(self, npc.uid, iid, made, feed, minute)
            graded = meal_grade is not None and iid in self.registry.items and (
                self.registry.items[iid].nutrition > 0 or iid in ("core:charcoal", "core:wood"))
            if graded:
                from .meal_quality import mark
                mark(self.state, npc.uid, iid, made, meal_grade)
            if made<qty:
                # Exact output may not disappear because a worker's hands are full.
                presence=getattr(self.state,"interior_actors",{}).get(npc.uid)
                plan=getattr(self.state,"interiors",{}).get(presence.space_id) if presence else None
                if plan is not None:
                    # A physically indoor batch cannot teleport overflow through
                    # the shell into an exterior service-court container.
                    from worldseed.systems.interior_state import InteriorPile
                    pile=next((p for p in plan.piles if p.x==presence.x and p.y==presence.y),None)
                    if pile is None:
                        pile=InteriorPile(self.state.uid("profession-overflow"),presence.x,presence.y,{})
                        plan.piles.append(pile)
                    pile.items[iid]=pile.items.get(iid,0)+(qty-made)
                    owner = f"{plan.uid}:pile:{pile.uid}"
                else:
                    key=pos_key(npc.x,npc.y,npc.z)
                    pile=self.state.ground_piles.setdefault(key,GroundPile(npc.x,npc.y,npc.z))
                    pile.items[iid]=pile.items.get(iid,0)+(qty-made)
                    owner = f"ground:{key}"
                if graded:
                    mark(self.state, owner, iid, qty-made, meal_grade)
                if feed is not None:
                    workshop_output(self, owner, iid, qty-made, feed, minute)
        return carried

    def _production_completed(self,task:dict)->bool:
        row=self.state.activity_reservations.get(str(task.get("reservation_uid","") or ""))
        return bool(task.get("production_completed") or (row and row.metadata.get("profession_outputs_applied")))

    def _mark_production_completed(self,task:dict)->None:
        task["production_completed"]=True
        row=self.state.activity_reservations.get(str(task.get("reservation_uid","") or ""))
        if row is not None:row.metadata["profession_outputs_applied"]=True

    def _salvage_tool_bonus(self,npc,definition,source:str=""):
        bonus=0
        for quality,minimum in definition.tool_qualities.items():
            available=max((self.registry.items[iid].quality(quality) for iid,qty in npc.inventory.items()
                           if qty>(1 if iid==source else 0) and iid in self.registry.items),default=0)
            if available<int(minimum):return None
            bonus+=min(2,max(0,available-int(minimum)))
        return min(4,bonus)

    def _salvage_plan(self,npc,town,minute:int,proc)->list[dict]:
        """Recover missing inputs from one real owned or paid-for misc item."""
        if self.salvaging is None:return []
        missing={iid for iid,qty in proc.inputs.items() if npc.inventory.get(iid,0)<qty}
        candidates=[]
        own=self.storage_access.own_storages(npc,town) if self.storage_access else self._containers(town.uid)
        for iid,definition in getattr(self.registry,"salvage",{}).items():
            if iid in getattr(npc,"equipment",{}).values():continue
            supplied=set(definition.yields)|{row.item_id for row in definition.rare_yields}
            useful=len(supplied&missing)
            if not useful or self._salvage_tool_bonus(npc,definition,iid) is None:continue
            held=npc.inventory.get(iid,0)>0
            stored=any(c.property_id in {npc.home_id,npc.workplace_id} and c.items.get(iid,0)>0 for c in own)
            market=self.commerce is not None and town.stocks.get(iid,0)>0
            if held or stored or market:candidates.append((-useful,not held,not stored,definition.minutes,iid,definition))
        for *_,iid,definition in sorted(candidates,key=lambda row:row[:-1]):
            storage=self._output_storage(npc,town)
            if storage is None:continue
            withdraw=self._withdraw_tasks(npc,town,storage,{iid:1},minute,proc.id)
            if withdraw is None:continue
            station=self._choose_station(npc,town,minute,(),proc=proc)
            if station is None:return []
            duration=max(8,int(definition.minutes)-int(npc.skills.get("salvaging",1)))
            reservation=self.activities.reserve(npc,station,minute,duration_minutes=duration,
                                                lease_minutes=max(240,duration+120),phase="salvage")
            if reservation is None:return []
            tasks=withdraw+self.activities._tasks_for(reservation,"salvage_materials",on_complete="profession_salvage")
            for task in tasks:
                task["profession_task"]=True;task["process_id"]=proc.id
                if task.get("kind")=="activity":task["salvage_item_id"]=iid
                if task.get("kind")=="move":task["physical_path"]=True;task["exact"]=True
            return tasks
        return []

    def complete_salvage(self,npc,town,task:dict,minute:int)->bool:
        if self.salvaging is None or self._production_completed(task):return False
        reservation=self.state.activity_reservations.get(str(task.get("reservation_uid","") or ""))
        if (reservation is None or reservation.actor_uid!=npc.uid or reservation.settlement_id!=town.uid
                or reservation.status!="completed"):return False
        iid=str(task.get("salvage_item_id","") or "")
        definition=getattr(self.registry,"salvage",{}).get(iid)
        if definition is None or npc.inventory.get(iid,0)<=0:return False
        if iid in getattr(npc,"equipment",{}).values():return False
        bonus=self._salvage_tool_bonus(npc,definition,iid)
        if bonus is None:return False
        skill=max(0,int(npc.skills.get("salvaging",0)))
        outputs=self.salvaging.roll_outputs(iid,min(6,2+skill//2),skill,self.seed,
                                            f"npc:{npc.uid}:{task.get('reservation_uid','')}:{iid}",tool_bonus=bonus)
        if not outputs:return False
        left=int(npc.inventory[iid])-1
        if left:npc.inventory[iid]=left
        else:npc.inventory.pop(iid,None)
        self._mark_production_completed(task)
        self._place_outputs(npc,outputs)
        self._gain_xp(npc,"salvaging",12+max(0,int(definition.difficulty))*2)
        return True

    def _water_station(self,npc,town):
        return next(iter(npc_water.well_stations(self, npc, town)), None)

    def _water_plan(self,npc,town,minute:int,proc)->list[dict]:
        storage=self._output_storage(npc,town)
        if storage is None:return []
        tasks=npc_water.draw_tasks(self,npc,town,minute,"draw_water",process_id=proc.id)
        if not tasks:return []
        return tasks+self._deposit_tasks(npc,storage,proc.outputs,proc.id)

    def complete_water(self,npc,town,task:dict,minute:int)->bool:
        return npc_water.complete_water(self,npc,town,task,minute)

    # ---------- lumberjack ----------

    def _logging_origin(self, npc, town):
        return (self.physicalization.destination_for(npc.workplace_id, npc.work_room_id)
                or WorldPos(int(town.x), int(town.y)))

    def _prepare_logging_access(self, *points):
        """Prepare only the camp apron or a reserved trip for local walking."""
        if not hasattr(self.world, "surface_reader"):
            return  # Legacy adapters already checked the cells with tile_at.
        # Local A* can only walk resident terrain. The 60-step search bounds
        # this rectangle to at most 3 x 3 chunks, including the work position.
        keys = [split_world(p)[0] for p in points]
        for y in range(min(k.y for k in keys), max(k.y for k in keys) + 1):
            for x in range(min(k.x for k in keys), max(k.x for k in keys) + 1):
                self.world.tile_at(chunk_origin(ChunkKey(x, y)))

    def _tree_use_position(self,pos:WorldPos,tile_at=None):
        rows=[]
        for dx,dy in ((0,-1),(-1,0),(1,0),(0,1)):
            p=WorldPos(pos.x+dx,pos.y+dy,0)
            passable=tile_at(p).terrain.passable if tile_at else self.world.is_passable(p)
            if passable and self.physicalization.passable(p,True):
                rows.append((p.y,p.x,p))
        return min(rows,key=lambda r:r[:2])[2] if rows else None

    def _tree_rings(self,origin,radius,claimed):
        """Yield unclaimed offsets in the planner's distance, row and column order."""
        for dist in range(2,radius+1):
            ring=[]
            for dx in range(-dist,dist+1):
                dy=dist-abs(dx);ring.append((dx,dy))
                if dy:ring.append((dx,-dy))
            ordered=sorted(set(ring),key=lambda p:(p[1],p[0]))
            yield dist,[(dx,dy) for dx,dy in ordered if (origin.x+dx,origin.y+dy) not in claimed]

    def _tree_target(self,npc,town,minute:int):
        self.ensure_profile(npc)
        forestry=max(1,int(npc.skills.get("forestry",1)))
        radius=min(60,24+forestry*4)
        origin=self._logging_origin(npc,town)
        claimed={(r.x,r.y) for r in self.state.activity_reservations.values()
                 if r.activity=="woodcutting" and r.status in {"active","reserved"}
                 and r.actor_uid!=npc.uid and (r.expires_minute<0 or minute<=r.expires_minute)}
        reader=getattr(self.world,"surface_reader",None)
        tile_at=reader() if reader else None
        tree_at=getattr(self.resources,"tree_at",None)
        candidates=[]
        # Manhattan rings stop as soon as a useful local stand is found.
        for dist,ring in self._tree_rings(origin,radius,claimed):
            for dx,dy in ring:
                pos=WorldPos(origin.x+dx,origin.y+dy,0)
                fv=tree_at(pos,minute,tile_at) if tree_at and tile_at else self.resources.feature_at(pos,minute)
                if fv is None or fv.stage!="mature":continue
                definition=self.registry.resources.get(fv.feature_id)
                if definition is None or "tree" not in set(definition.tags):continue
                use=self._tree_use_position(pos,tile_at)
                if use is None:continue
                value=sum(
                    max(1,int(getattr(self.registry.items.get(iid),"base_value",0) or 1))*int(lo+hi)
                    for iid,(lo,hi) in definition.yields.items()
                )
                candidates.append((-value,dist,pos.y,pos.x,pos,use,definition))
                if len(candidates)>=12:break
            if len(candidates)>=12 or (candidates and dist>=10):break
        return self._best_tree(candidates) if candidates else None

    @staticmethod
    def _best_tree(candidates):
        return min(candidates, key=lambda r: r[:4])

    def _logging_plan(self,npc,town,minute:int,proc):
        # A lodge receives the cut timber where joiners can work it. Keep
        # the home reserve as a fallback for older yards or a full store.
        lookup = getattr(self.physicalization, "structure_by_id", None)
        site = lookup(npc.workplace_id) if lookup else None
        lodge = site and site.function == "logging_camp" and site.enclosed and not site.destroyed
        storage = (self._work_storage(npc, town) if lodge else None) or self._output_storage(npc, town)
        if storage is None:return []
        cargo={iid for iid in self.OUTPUT_TAGS["lumberjack"] if int(npc.inventory.get(iid,0))>0}
        if cargo:
            return self._deposit_tasks(npc,storage,sorted(cargo),proc.id)
        # Both a completed haul and a wait after a fruitless search use the
        # real camp. Prepare its apron for resident-only walking even when
        # the search will not touch a single candidate on this chunk.
        origin = self._logging_origin(npc, town)
        self._prepare_logging_access(origin.moved(-2, -2), origin.moved(2, 2))
        target=self._tree_target(npc,town,minute)
        if target is None:return []
        _,distance,_,_,pos,use,definition=target
        skill=max(1,int(npc.skills.get("woodcutting",1))) + npc_progression.proficiency(npc, "woodcutting")
        affordance=ActivityAffordance(
            uid=f"affordance:tree:{pos.x}:{pos.y}:0",
            activity="woodcutting",settlement_id=town.uid,
            target_uid=f"natural-resource:{pos.x}:{pos.y}:0:{definition.id}",
            target_kind="natural_resource",workplace_role=npc.occupation,
            x=pos.x,y=pos.y,z=0,use_x=use.x,use_y=use.y,use_z=0,
            work_bonus=skill,tags=("tree","woodcutting"),
        )
        duration=work_minutes(npc,max(8,int(definition.minutes)*max(45,100-skill*6)//100))
        reservation=self.activities.reserve(
            npc,affordance,minute,duration_minutes=duration,
            lease_minutes=max(180,distance*8+duration+60),phase="fell",
        )
        if reservation is None:return []
        self._prepare_logging_access(origin, pos, use)
        tasks=self.activities._tasks_for(reservation,"fell_tree",on_complete="profession_resource")
        for t in tasks:
            t["profession_task"]=True;t["process_id"]=proc.id
            t["resource_pos"]=[pos.x,pos.y,0];t["resource_id"]=definition.id
            if t.get("kind")=="move":t["exact"]=True;t["physical_path"]=True
        tasks += self._deposit_tasks(npc,storage,sorted(definition.yields),proc.id)
        return tasks

    def complete_resource(self,npc,town,task:dict,minute:int)->bool:
        raw=task.get("resource_pos") or []
        if len(raw)!=3:return False
        pos=WorldPos(int(raw[0]),int(raw[1]),int(raw[2]))
        claim=self.state.activity_reservations.get(task.get("reservation_uid",""))
        if (not claim or claim.actor_uid!=npc.uid or claim.settlement_id!=town.uid
                or (npc.occupation, task.get("process_id")) not in {
                    ("lumberjack", "core:logging"), ("coal_man", "core:charcoal_burn")}
                or claim.status=="cancelled" or claim.activity!="woodcutting"
                or (claim.expires_minute>=0 and minute>claim.expires_minute)
                or minute<max(claim.started_minute,claim.reserved_minute)+claim.duration_minutes
                or claim.target_uid!=f"natural-resource:{pos.x}:{pos.y}:{pos.z}:{task.get('resource_id')}"
                or (claim.x,claim.y,claim.z)!=(pos.x,pos.y,pos.z)
                or npc.uid in self.state.interior_actors or npc.z!=pos.z
                or abs(npc.x-pos.x)+abs(npc.y-pos.y)>1 or self._production_completed(task)):
            return False
        fv=self.resources.feature_at(pos,minute)
        if fv is None or fv.stage!="mature" or fv.feature_id!=task.get("resource_id"):
            return False
        definition=self.registry.resources.get(fv.feature_id)
        if definition is None:return False
        outputs={}
        skill=max(1,int(npc.skills.get("woodcutting",1))) + npc_progression.proficiency(npc, "woodcutting")
        for iid,(lo,hi) in sorted(definition.yields.items()):
            span=max(1,int(hi)-int(lo)+1)
            qty=int(lo)+int(hash_u64(self.seed,"npc-resource-yield",npc.uid,pos.x,pos.y,minute,iid)%span)
            qty+=skill//5
            if qty>0:outputs[iid]=qty
        if not outputs:return False
        self._mark_production_completed(task)
        from . import ore_quality
        axe = ore_quality.worker_tool(self.registry, npc, "chop")
        timber = ore_quality.assay(getattr(self, "industry", None), self.seed, pos,
                                   ore_quality.WOOD, skill, 0, axe)
        self._place_outputs(npc, outputs, meal_grade=timber)
        self.state.resource_depletion[pos_key(pos.x,pos.y,pos.z)]=int(minute)
        self.resources.revision+=1
        self._gain_xp(npc,"woodcutting",14)
        self._gain_xp(npc,"forestry",6)
        if npc.work_assignment_day == minute // 1440:
            npc.work_hours_today = min(24, npc.work_hours_today + 1)
        return True

    # ---------- farmer ----------

    def _field_layout(self,town,crop_id=""):
        """Project static geometry once per plan. Titles and beds stay live."""
        skeleton=self.physicalization.skeleton_for(town.uid)
        if skeleton is None:return (), ()
        revision = getattr(self.physicalization, "revision", None)
        key = town.uid, revision, id(skeleton)
        cache = getattr(self, "_farm_layouts", None)
        if cache and key in cache:
            return cache[key]
        fields = sorted((p for p in skeleton.parcels
                         if p.kind == "farm" and getattr(p, "purpose", "field") == "field"), key=lambda p:p.uid)
        if crop_id and not any(getattr(p, "crop_id", "") in {"", crop_id} for p in fields):
            return (), ()
        cells = [(int(x),int(y)) for p in fields for x,y in p.cells]
        allowed = set(self._harvest_cells(skeleton,cells)) if cells else set()
        beds = [(p.uid, getattr(p,"crop_id",""), tuple((x,y) for x,y in p.cells if (x,y) in allowed))
                for p in fields]
        gates = [(p.x,p.y) for p in skeleton.pieces if getattr(p,"role","") == "field_gate"]
        if revision is not None:
            if cache is None or len(cache) >= 16:
                self._farm_layouts = cache = {}
            cache[key] = beds, gates
        return beds, gates

    def _field_cells(self,town,crop_id=""):
        beds, _ = self._field_layout(town, crop_id)
        owners = getattr(town, "property_owners", {})
        cells = {cell for uid, kind, points in beds if owners.get(uid) != "player"
                 and (not crop_id or not kind or kind == crop_id) for cell in points}
        return sorted(cells, key=lambda p:(p[1],p[0]))

    def _harvest_cells(self,skeleton,cells):
        # Exclude physical fences, huts, storage, and plan-owned walking lanes.
        blocked=set()
        for piece in skeleton.pieces:
            definition=self.registry.settlement_pieces.get(piece.piece_id)
            if definition is not None and (not definition.passable or getattr(piece,"role","") in {"field_gate","pen_gate"}):
                blocked.add((int(piece.x),int(piece.y)))
        blocked.update((int(x),int(y)) for road in getattr(skeleton,"roads",()) for x,y in road.polyline)
        return sorted(set(cells)-blocked,key=lambda p:(p[1],p[0]))

    def _crop_for_process(self,proc_id:str):
        proc=self.registry.settlement_processes.get(str(proc_id))
        if proc is None or proc.occupation!="farmer" or not proc.id.startswith("core:field_"):return None
        return next((crop.id for crop in sorted(self.registry.crops.values(),key=lambda c:c.id)
                     if crop.harvest_item==proc.priority_good),None)

    def _farm_affordance(self,npc,town,pos:WorldPos,action:str,minute:int,duration:int):
        affordance=ActivityAffordance(
            uid=f"affordance:field:{pos.x}:{pos.y}:{action}",
            activity=f"farm_{action}",settlement_id=town.uid,
            target_uid=f"field:{pos.x}:{pos.y}:0",target_kind="field",
            workplace_role="farmer",x=pos.x,y=pos.y,z=0,
            use_x=pos.x,use_y=pos.y,use_z=0,
            work_bonus=int(npc.skills.get("farming",1)),tags=("field",action),
        )
        return self.activities.reserve(npc,affordance,minute,duration_minutes=duration,lease_minutes=180,phase=action)

    def _field_jobs(self, npc, town, crop, minute):
        """Use the same plot and reservation checks for labor selection and trips."""
        from worldseed.systems.cultivation import in_season
        planting = minute is None or in_season(crop, minute)
        claimed = {(row.use_x, row.use_y) for row in self.state.activity_reservations.values()
                   if row.status in {"reserved", "active"} and row.actor_uid != npc.uid
                   and row.use_z == 0 and not row.metadata.get("space_id")
                   and (minute is None or row.expires_minute < 0 or row.expires_minute >= minute)}
        # Walk the growing rows once per shift block before going back for supplies.
        # Reuse the same reservation and parcel checks as sowing and harvest.
        inspect = (minute is not None and getattr(self.world, "settlement_plan_version", 0) >= 19
                   and not npc.inventory.get(crop.seed_item)
                   and not any(m.get("type") == "field_round" and m.get("minute", -180) > minute - 180
                               for m in npc.memories))
        ripe, stressed, empty, growing = [], [], [], []
        for x, y in self._field_cells(town, crop.id):
            if (x, y) in claimed:
                continue
            key = pos_key(x, y, 0)
            plot = self.state.crops.get(key)
            if key in getattr(self.state, "channels", ()):
                continue
            if plot is None:
                if planting and key not in self.state.structures and key not in self.state.containers:
                    empty.append((x, y))
            elif (plot.crop_id == crop.id and not plot.player_sown
                  and not (plot.harvest_until and (minute is None or plot.harvest_until > minute))):
                if plot.mature:
                    ripe.append((x, y))
                elif plot.health < 85 or plot.weeds >= 20 or plot.vermin >= 2:
                    stressed.append(plot)
                elif plot.moisture < 55:
                    soil = self.state.soils.get(key)
                    if (plot.moisture < 35 or not soil or not soil.subsoil_capacity
                            or soil.root_water + soil.subsoil_water < 24):
                        stressed.append(plot)
                if inspect and not plot.mature:
                    growing.append((x, y))
        return ripe, stressed, empty, growing

    def _farm_seeds(self, npc, town, seed, owned_containers=None):
        stores = self._containers(town.uid) if owned_containers is None else owned_containers
        return sum(max(0, int(c.items.get(seed, 0))) for c in stores
                   if c.property_id and c.property_id in {npc.home_id, npc.workplace_id}
                   and (not c.interior_space_id or self.storage_access is not None))

    def farm_work_priority(self, npc, town, proc, owned_containers=None, *, minute=None) -> int:
        """Read-only suitability for a named worker. Do not reserve or prepare the field."""
        if npc.occupation != "farmer" or not npc.workplace_id or self.physicalization is None:
            return 0
        crop = self.registry.crops.get(self._crop_for_process(proc.id))
        if crop is None:
            return 0
        ripe, stressed, empty, growing = self._field_jobs(npc, town, crop, minute)
        if ripe:
            return 3
        if stressed:
            return 2
        if growing:
            return 1
        if not empty:
            return 0
        seed = crop.seed_item
        if npc.inventory.get(seed, 0) > 0:
            return 1
        if self.goods.carry_fit(npc, seed) < 1:
            return 0
        if self._farm_seeds(npc, town, seed, owned_containers):
            return 1
        if self.commerce and not town.stocks.get(seed,0) and self.state.trade_routes:
            # A missing seed can justify a procurement trip. Utility scoring
            # never posts an order or spends the worker's money.
            return 1
        return int(self.commerce is not None and town.stocks.get(seed, 0) > 0
                   and npc.wealth >= self.commerce.economy.trade_price(town.uid, seed, True))

    def _farmer_plan(self, npc, town, minute, proc):
        crop = self.registry.crops.get(self._crop_for_process(proc.id))
        storage = self._output_storage(npc, town)
        if crop is None or storage is None:
            return []
        if npc.inventory.get(crop.harvest_item, 0) > 0:
            return self._deposit_tasks(npc, storage, [crop.harvest_item, crop.seed_item], proc.id)

        ripe, stressed, empty, growing = self._field_jobs(npc, town, crop, minute)
        def nearest(point):
            x, y = point
            return abs(npc.x-x) + abs(npc.y-y), y, x

        withdraw = []
        if ripe:
            action, duration = "harvest", max(8, 18-int(npc.skills.get("farming", 1))-npc_progression.proficiency(npc, "farming"))
            x, y = min(ripe, key=nearest)
        elif stressed:
            action, duration = "tend", 10
            plot = min(stressed, key=lambda p: (p.moisture >= 35, p.vermin < 2, p.weeds < 20,
                                               p.moisture, p.health, nearest((p.x, p.y))))
            x, y = plot.x, plot.y
            if plot.moisture >= 35 and plot.vermin >= 2:
                action, duration = "trap", 12
            elif plot.moisture >= 35 and plot.weeds >= 20:
                action, duration = "weed", 8
            elif plot.moisture < 55 and npc.inventory.get(npc_water.WATER, 0) < 1:
                demand = sum((55 - p.moisture + 34) // 35 for p in stressed if p.moisture < 55)
                draw = npc_water.draw_tasks(self, npc, town, minute, "irrigation",
                                            demand=demand, process_id=proc.id)
                if draw:
                    # Re-evaluate the driest unclaimed plot after drawing.
                    # Rain or another farmer can change it during the trip.
                    return draw
                if self.goods.carry_fit(npc, npc_water.WATER):
                    supply = self._withdraw_tasks(npc, town, storage, {npc_water.WATER:1}, minute, proc.id)
                    if supply:
                        return supply
                if self._water_station(npc,town):
                    return [dict(kind="wait", reason="water", duration_minutes=10)]
        elif growing:
            action, duration = "inspect", 22
            x, y = min(growing, key=nearest)
        elif empty:
            action, duration = "plant", 12
            seed = crop.seed_item
            if npc.inventory.get(seed, 0) < 1:
                # Bring seed for nearby empty beds. Buy extras only when the
                # worker can keep half their purse for household necessities.
                available = self._farm_seeds(npc, town, seed)
                if not available and self.commerce and not town.stocks.get(seed,0):
                    from .caravan_orders import request_seed
                    if request_seed(self.commerce.economy,npc,town,seed,min(24,len(empty)),minute):
                        return [dict(kind="wait", reason="seed delivery", duration_minutes=30)]
                    if any(o.item_id == seed and o.town_uid == town.uid
                           for o in self.state.freight_orders.values()):
                        return [dict(kind="wait", reason="seed delivery", duration_minutes=30)]
                if not available and self.commerce and town.stocks.get(seed, 0):
                    price = max(1, self.commerce.economy.trade_price(town.uid, seed, True))
                    available = min(town.stocks[seed], npc.wealth // (2*price))
                quantity = min(4, len(empty), max(1, available), self.goods.carry_fit(npc, seed))
                if not quantity:
                    return []
                withdraw = self._withdraw_tasks(npc, town, storage, {seed: quantity}, minute, proc.id)
                if withdraw is None:
                    return []
            # A straight-line "nearest" plot from the market may be behind
            # the far end of a long fence. Start rows beside the field gate.
            _, gates = self._field_layout(town)
            if gates:
                gx, gy = min(gates, key=nearest)
                x, y = min(empty, key=lambda p: (abs(p[0]-gx) + abs(p[1]-gy), nearest(p)))
            else:
                x, y = min(empty, key=nearest)
        else:
            return []

        row = self._farm_affordance(npc, town, WorldPos(x, y, 0), action, minute, work_minutes(npc, duration))
        if row is None:
            return []
        # Only the field step requires standing on the exact tile. Keep the
        # original reach, access and payment rules for market and store walks.
        tasks = self.activities._tasks_for(row, "farm_" + action, on_complete="profession_farm")
        for task in tasks:
            task.update(profession_task=True, process_id=proc.id, farm_action=action, crop_id=crop.id)
            if action == "tend" and plot.moisture < 55 and npc.inventory.get(npc_water.WATER,0):
                task["water_use"] = "field"
            if task["kind"] == "move":
                task.update(exact=True, physical_path=True)
            if action == "plant":
                task["seed_item"] = crop.seed_item
        if action == "harvest":
            tasks += self._next_harvest(npc, town, minute, crop, proc, ripe, x, y, duration)
            tasks += self._deposit_tasks(npc, storage, [crop.harvest_item, crop.seed_item], proc.id)
        return withdraw + tasks

    def _next_harvest(self, npc, town, minute, crop, proc, ripe, x, y, duration):
        """Walk a short row before unloading. Each plant keeps its own timed lease."""
        if len(ripe) <= 1:
            return []
        goods = self.registry.items[crop.harvest_item]
        seeds = self.registry.items[crop.seed_item]
        maximum = crop.yield_max + max(0, int(npc.skills.get("farming", 1))) // 4
        load = self.goods.inventory_load(npc)
        capacity = self.goods.carry_capacity(npc)
        per_bed = (goods.mass_g * maximum + seeds.mass_g * max(1,maximum//2),
                   goods.volume_ml * maximum + seeds.volume_ml * max(1,maximum//2))
        limit = min(4, *((cap-used)//max(1,per) for cap, used, per in zip(capacity,load,per_bed)))
        available = set(ripe)
        tasks = []
        for _ in range(1, limit):
            available.discard((x,y))
            cell = next((p for p in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)) if p in available), None)
            if cell is None:
                break
            x,y = cell
            row = self._farm_affordance(npc,town,WorldPos(x,y),"harvest",minute,work_minutes(npc,duration))
            if not row:
                break
            extra = self.activities._tasks_for(row,"farm_harvest",on_complete="profession_farm")
            for step in extra:
                step.update(profession_task=True,process_id=proc.id,farm_action="harvest",crop_id=crop.id)
                if step["kind"] == "move":
                    step.update(exact=True,physical_path=True)
            tasks.extend(extra)
        return tasks

    def complete_farm(self, npc, town, task: dict, minute: int) -> bool:
        from worldseed.systems.cultivation import in_season, irrigate_plot, sow, reap
        reservation = self.state.activity_reservations.get(str(task.get("reservation_uid", "")))
        action = task.get("farm_action")
        crop = self.registry.crops.get(task.get("crop_id"))
        if (not reservation or not crop or reservation.actor_uid != npc.uid
                or reservation.settlement_id != town.uid or reservation.status != "completed"
                or reservation.activity != f"farm_{action}" or self._production_completed(task)):
            return False
        pos = WorldPos(reservation.use_x, reservation.use_y, 0)
        key = pos_key(pos.x, pos.y, 0)
        if (key in getattr(self.state, "channels", ()) or (npc.x,npc.y,npc.z) != (pos.x,pos.y,pos.z)
                or npc.uid in self.state.interior_actors
                or (pos.x, pos.y) not in self._field_cells(town, crop.id)):
            return False
        plot = self.state.crops.get(key)
        if action == "plant":
            seed = crop.seed_item
            if (not in_season(crop, minute) or npc.inventory.get(seed, 0) < 1
                    or plot is not None or key in self.state.structures or key in self.state.containers):
                return False
            npc.inventory[seed] -= 1
            if not npc.inventory[seed]:
                del npc.inventory[seed]
            field = (self.physicalization.field_at(pos)
                     if getattr(self.world, "settlement_plan_version", 0) >= 19 else None)
            sow(self.state, crop, pos, minute, crops=self.registry.crops, field=field)
            self._gain_xp(npc, "farming", 8)
            self._gain_xp(npc, "soilcraft", 4)
        elif (plot is None or plot.crop_id != crop.id or plot.player_sown
              or plot.harvest_until > minute):
            return False
        elif action == "inspect" and not plot.mature:
            # Catch weeds and early pest signs before they warrant a dedicated trip.
            plot.weeds = max(0, plot.weeds - 5)
            plot.vermin = max(0, plot.vermin - 1)
            npc.memories.append(dict(type="field_round", subject=key, minute=minute, salience=2, valence=0))
            npc.memories = npc.memories[-40:]
        elif action in {"weed", "trap"}:
            from .cultivation import clear_bed
            if not clear_bed(plot, action):
                return False
            self._gain_xp(npc, "farming", 5)
            self._gain_xp(npc, "soilcraft", 2)
        elif action == "tend" and not plot.mature:
            if plot.moisture < 55:
                if not npc_water.use_flask(npc):
                    return False
                irrigate_plot(self.state, plot, 35)
                reservation.metadata["water_used"] = 1
            elif plot.health >= 85:
                return False
            plot.health = min(100, plot.health + 4)
            self._gain_xp(npc, "farming", 3)
            self._gain_xp(npc, "soilcraft", 3)
        elif action == "harvest" and plot.mature:
            span = max(1, crop.yield_max - crop.yield_min + 1)
            base = crop.yield_min + hash_u64(self.seed, "npc-crop-yield", npc.uid, pos.x, pos.y, minute) % span
            amount, seeds = reap(self.state, plot, base, npc.skills.get("farming", 1))
            self._place_outputs(npc, {crop.harvest_item: amount, crop.seed_item: seeds})
            self._gain_xp(npc, "farming", 14)
            self._gain_xp(npc, "soilcraft", 5)
        else:
            return False
        self._mark_production_completed(task)
        if npc.work_assignment_day == minute // 1440:
            npc.work_hours_today = min(24, npc.work_hours_today + 1)
        return True

    # ---------- public planning / activity completion ----------

    def plan_work(self,npc,town,minute:int)->list[dict]:
        if not self.supports_physical_work(npc,town):return []
        self.ensure_profile(npc)
        proc=self._process_for(npc,minute)
        if proc is None:return []
        outputs=set(proc.outputs)|set(self.OUTPUT_TAGS.get(npc.occupation,()))
        if proc.id in outdoor_trades.JOBS:
            outputs.update(outdoor_trades.cargo(self, proc))
        outputs.update(iid for iid,qty in npc.inventory.items() if qty>0 and iid in self.registry.items
                       and "craft_component" in self.registry.items[iid].tags)
        storage=self._output_storage(npc,town)
        if storage is not None and any(npc.inventory.get(iid,0)>0 for iid in outputs-set(proc.inputs)):
            # Persisted task order must not depend on Python's process hash seed.
            return self._deposit_tasks(npc,storage,sorted(outputs.difference(proc.inputs)),proc.id)
        # A full pantry can keep a farmer on surplus errands for the entire
        # shift. Tend the assigned parcel first, retaining sales after deposit.
        field_work=npc.occupation=="farmer" and proc.id.startswith("core:field_")
        if field_work:
            tasks=self._farmer_plan(npc,town,minute,proc)
            if tasks:return tasks
        if self.commerce is not None:
            # Round-trip recipes can return an input alongside a byproduct.
            # Selling that shared store first can starve the assigned shift.
            sale=self.commerce.plan_surplus(npc,town,outputs-set(proc.inputs),minute)
            if sale:return sale
        if field_work:return outdoor_trades.farm_help(self,npc,town,minute,storage)
        if proc.id=="core:charcoal_burn":
            from .coal_man import plan
            return plan(self,npc,town,minute,proc)
        if proc.id in outdoor_trades.JOBS:
            return outdoor_trades.plan(self,npc,town,minute,proc,storage)
        if proc.id=="core:draw_settlement_water":return self._water_plan(npc,town,minute,proc)
        if npc.occupation=="lumberjack" and proc.id=="core:logging":return self._logging_plan(npc,town,minute,proc)
        return self._workshop_plan(npc,town,minute,proc)

    def complete_activity(self,npc,town,task:dict,minute:int)->bool:
        if self._production_completed(task):return False
        marker=str(task.get("on_complete",""))
        result=False
        if marker=="profession_process":result=self.complete_process(npc,town,task,minute)
        elif marker=="profession_salvage":result=self.complete_salvage(npc,town,task,minute)
        elif marker=="profession_resource":result=self.complete_resource(npc,town,task,minute)
        elif marker=="profession_farm":result=self.complete_farm(npc,town,task,minute)
        elif marker=="profession_water":result=self.complete_water(npc,town,task,minute)
        elif marker=="profession_outdoor":result=outdoor_trades.complete(self,npc,town,task,minute)
        elif marker=="profession_charcoal":
            from .coal_man import complete
            result=complete(self,npc,town,task,minute)
        if result:self._mark_production_completed(task)
        return result
