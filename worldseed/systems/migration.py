from __future__ import annotations

from worldseed.systems.regional_markets import calculate, hardship, open_road

from worldseed.core.rng import hash_u64
from worldseed.systems.history import HistorySystem
from worldseed.systems.state import LivingWorldState, MigrationCohortState
from worldseed.systems.pathfinding import HierarchicalPathfinder


class MigrationSystem:
    """Aggregate migration/refugees with named representative NPCs when available."""

    regional_calculation = staticmethod(calculate)

    def __init__(self, state: LivingWorldState, seed: bytes, history: HistorySystem) -> None:
        self.state = state
        self.seed = seed
        self.history = history
        self.pathfinder = HierarchicalPathfinder(state, seed)
        self.npc_index = None
        self.employment = None
        self._strain = {}
        self._inbound = {}
        self._roads = {}

    def _beds(self, town):
        return town.housing_capacity - self._inbound.get(town.uid, 0)

    def _distance(self, origin, town):
        road = self._roads.get(origin.uid, {}).get(town.uid)
        if road is not None:
            return road.travel_minutes // 120 + road.danger
        return abs(town.region_x-origin.region_x) + abs(town.region_y-origin.region_y)

    def _pressure(self, town) -> int:
        faction = self.state.factions.get(town.faction_id)
        war = 35 if faction and faction.at_war else 0
        housing = min(35, town.homeless * 3)
        poverty = 15 if town.wealth < max(50, town.population) else 0
        return min(100, town.food_stress + self._strain.get(town.uid, 0) + war + housing + poverty)

    def _destination(self, origin, towns):
        pressure = self._pressure(origin)
        if pressure < 45:
            return None
        candidates = [d for d in towns if d.uid != origin.uid and self._pressure(d) + 20 < pressure
                      and self._beds(d) - d.population > 2]
        if not candidates:
            return None
        dest = min(candidates, key=lambda d: (self._pressure(d) * 5 + self._distance(origin, d), d.uid))
        count = min(max(1, origin.population // 25), max(1, self._beds(dest) - dest.population), 12)
        return dest, pressure, count

    def monthly_update(self, minute: int) -> None:
        towns = sorted((s for s in self.state.settlements.values() if s.population > 5), key=lambda s: s.uid)
        self._strain = hardship(self, towns)
        for cohort in self.state.migration_cohorts.values():
            if cohort.status in {"traveling", "gathering"}:
                uid = cohort.destination
                self._inbound[uid] = self._inbound.get(uid, 0) + cohort.count
        for road in sorted(self.state.trade_routes.values(), key=lambda r: (r.travel_minutes, r.uid)):
            if open_road(self.state, road):
                self._roads.setdefault(road.origin, {}).setdefault(road.destination, road)
        try:
            self._departures(towns, minute)
        finally:
            self._strain.clear()
            self._inbound.clear()
            self._roads.clear()

    def _departures(self, towns, minute):
        for origin in towns:
            if any(c.origin == origin.uid and c.status in {"gathering", "traveling"} for c in self.state.migration_cohorts.values()):
                continue
            options = towns
            if self.state.trade_routes:
                options = [self.state.settlements[uid] for uid in self._roads.get(origin.uid, {})
                           if self.state.settlements[uid].population > 5]
            choice = self._destination(origin, options)
            if choice is None:
                continue
            dest, pressure, count = choice
            month = minute // (30 * 1440)
            if hash_u64(self.seed, "migration-depart", origin.uid, dest.uid, month) % 100 >= min(80, pressure):
                continue
            route = self._roads.get(origin.uid, {}).get(dest.uid)
            if route is not None:
                count = min(count, route.capacity)
            if count <= 0:
                continue
            origin.population -= count
            reason = "war" if self.state.factions.get(origin.faction_id) and self.state.factions[origin.faction_id].at_war else "hardship"
            self._inbound[dest.uid] = self._inbound.get(dest.uid, 0) + count
            if reason == "hardship" and self._strain.get(origin.uid, 0) >= 15:
                reason = "shortages and lack of work"
            if route is None:
                route = self.pathfinder.regional_path((origin.region_x, origin.region_y), (dest.region_x, dest.region_y))
            travel=max(1440,route.travel_minutes)
            uid = self.state.uid("migration")
            named = sorted((n for n in self.state.npcs.values() if n.alive and n.settlement_id == origin.uid
                            and n.age >= 16 and not n.employment and not n.migration_uid
                            and not any(t.get("dock_ship") or t.get("shipment_uid") or t.get("cart_uid") for t in n.tasks)
                            and not (n.family_uid and n.family_uid in self.state.households)),
                           key=lambda n: n.uid)[:min(3,count)]
            for n in named:
                n.goal = "migrate"
                n.occupation = "migrant"
            cohort = MigrationCohortState(uid, origin.uid, dest.uid, count, reason, minute, minute+travel, "traveling", sum(n.wealth for n in named), [n.uid for n in named])
            if dest.uid in self._roads.get(origin.uid, {}):
                cohort.route_id = route.uid
            self.state.migration_cohorts[uid] = cohort
            self.history.record("refugees" if reason == "war" else "migration", f"{count} people left {origin.name} for {dest.name} because of {reason}.", minute, origin.region_x, origin.region_y, [origin.uid,dest.uid,uid], salience=35 if reason=="war" else 20)

    def _can_arrive(self, cohort, road, minute):
        def usable(edge):
            return (edge.origin == cohort.origin and edge.destination == cohort.destination
                    and edge.capacity >= cohort.count and open_road(self.state, edge))
        if road and usable(road):
            return True
        other = min((r for r in self.state.trade_routes.values() if usable(r)),
                    key=lambda r: (r.travel_minutes, r.uid), default=None)
        if other is not None:
            cohort.route_id = other.uid
            cohort.arrive_minute = minute + max(60, other.travel_minutes)
        else:
            cohort.arrive_minute = minute + 60
        return False

    def process(self, minute: int) -> None:
        if self.employment is not None:
            self.employment.moves.process(minute)
        for cohort in self.state.migration_cohorts.values():
            if cohort.job or cohort.status != "traveling" or cohort.arrive_minute > minute:
                continue
            dest = self.state.settlements.get(cohort.destination)
            origin = self.state.settlements.get(cohort.origin)
            if not dest:
                cohort.status = "lost"
                continue
            # Route danger/war can cost part of a refugee cohort without deleting all consequences.
            road = self.state.trade_routes.get(cohort.route_id)
            if cohort.route_id and not self._can_arrive(cohort, road, minute):
                continue
            danger = 5 + (road.danger // 3 if road else 0)
            if origin and self.state.factions.get(origin.faction_id) and self.state.factions[origin.faction_id].at_war:
                danger += 20
            loss = 0
            if hash_u64(self.seed,"migration-danger",cohort.uid) % 100 < danger:
                loss = min(cohort.count-1, max(0, cohort.count//4))
            arrived = max(0, cohort.count-loss)
            dest.population += arrived
            cohort.status = "arrived"
            for uid in cohort.npc_uids:
                npc = self.state.npcs.get(uid)
                if npc and npc.alive:
                    npc.settlement_id = dest.uid
                    npc.faction_id = dest.faction_id
                    npc.x, npc.y, npc.z = dest.x, dest.y, 0
                    npc.goal = "work"
                    npc.tasks.clear()
                    npc.property_id = npc.home_id = npc.workplace_id = ""
                    if self.npc_index is not None:
                        self.npc_index(npc)
            self.history.record("migration_arrival", f"{arrived} migrants from {origin.name if origin else cohort.origin} arrived in {dest.name}." + (f" {loss} were lost on the road." if loss else ""), minute, dest.region_x, dest.region_y, [cohort.uid,dest.uid], salience=22)
        cutoff=minute-90*1440
        for uid,cohort in list(self.state.migration_cohorts.items()):
            if cohort.status!="traveling" and cohort.arrive_minute<cutoff:self.state.migration_cohorts.pop(uid,None)
