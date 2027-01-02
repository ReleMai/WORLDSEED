from __future__ import annotations
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from worldseed.systems.state import LivingWorldState, SettlementState
from worldseed.systems.names import place_name
from worldseed.systems.history import HistorySystem
from worldseed.systems.economy import working_population
from worldseed.systems.settlement_growth import construction_supplies, fund_project

class SettlementLifecycleSystem:
    def __init__(self,state:LivingWorldState,seed:bytes,history:HistorySystem):
        self.state=state;self.seed=seed;self.history=history;self.region_planner=None
        self.develop = None
    def attach_region_planner(self,planner)->None:self.region_planner=planner
    def monthly_update(self,minute:int)->None:
        month=minute//(30*1440)
        for s in list(self.state.settlements.values()):
            if s.population<=5 or (s.food_stress>=100 and s.population<15):
                self.history.record('collapse',f'{s.name} ceased to function as a permanent settlement.',minute,s.region_x,s.region_y,[s.uid],salience=75)
                # inhabitants are marked migrant rather than deleted from history.
                for n in self.state.npcs.values():
                    if n.settlement_id==s.uid and n.alive:n.occupation='migrant';n.goal='migrate'
                # Building counts are derived from the physical plan; collapse
                # may not invent a parallel ruin/house authority.
                s.population=max(0,s.population);s.food_stress=100;s.homeless=max(0,s.population)
                continue
            if self.develop and self.develop(s, minute):
                continue
            self._try_foundation(s, month, minute)

    def _try_foundation(self, town, month, minute):
        # Most villages run out of beds well below city size. At most one
        # fifth of a crowded village may leave, including dependents.
        crowded = (town.housing_capacity > 0 and town.population >= 60
                   and town.population * 10 >= town.housing_capacity * 9)
        if (not crowded and town.population < 180) or town.food_stress >= 25:
            return
        if hash_u64(self.seed, "found-colony", town.uid, month) % 100 >= 12:
            return
        directions = ((1, 0), (-1, 0), (0, 1), (0, -1))
        dx, dy = directions[hash_u64(self.seed, "colony-dir", town.uid, month) % 4]
        rx, ry = town.region_x + dx, town.region_y + dy
        uid = f"settlement:{rx}:{ry}"
        # Exploration owns realization. A missing cached or unopened site
        # cannot trigger regional planning from the monthly social update.
        if (uid in self.state.settlements or self.region_planner is None
                or f"{rx},{ry}" not in self.state.realized_regions):
            return
        plan = self.region_planner.read_prepared(rx, ry)
        if not plan or not plan.settlement_present or plan.settlement_anchor is None:
            return
        population = max(12, town.population // 10)
        workers = working_population(population)
        wheat = max(40, 2 * population)
        cargo = construction_supplies(town.stocks, wood=20, stone=15)
        if (not cargo or town.wealth < 240 or town.labor_pool.get("general", 0) < workers
                or town.stocks.get("core:wheat_seed", 0) < 10
                or town.stocks.get("core:wheat", 0) - wheat < town.population // 2):
            return
        cargo.update({"core:wheat": wheat, "core:wheat_seed": 10})
        rng = PCG32(derive_seed(self.seed, "colony", town.uid, month))
        child = SettlementState(
            uid, place_name(rng), rx, ry, *plan.settlement_anchor, population,
            town.culture_id, town.religion_id, town.faction_id,
            wealth=120, stocks=cargo, food_stress=15, law=dict(town.law),
            knowledge=list(town.knowledge),
        )
        if town.founding_population:
            child.founding_population = population
            child.founding_prosperity = min(40, town.founding_prosperity // 2)
        fund_project(town, cargo, child.wealth, workers, "foundation")
        from .meal_quality import move
        move(self.state, cargo, town.uid, child.uid)
        town.population -= population
        self.state.settlements[uid] = child
        self.history.record("foundation", f"{population} settlers from {town.name} founded {child.name}.",
                            minute, rx, ry, [town.uid, child.uid], salience=60)
