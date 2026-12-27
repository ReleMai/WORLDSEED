"""An accepted vacancy moves an intact household over a selected road."""
from collections import Counter, defaultdict

from worldseed.core.coords import WorldPos
from worldseed.systems.employment import available
from worldseed.systems.household_economy import debit_purses, record_work_trade
from worldseed.systems.npc_metabolism import daily_food_cost
from worldseed.systems.state import MigrationCohortState


class JobMigration:
    def __init__(self, jobs):
        self.jobs = jobs
        self.state = jobs.state
        self.npc_system = None
        self.population_binder = None

    def _open(self, route):
        if not route or not route.physical_route_id or route.capacity <= 0 or route.travel_minutes <= 0:
            return False
        road = self.state.route_infrastructure.get(route.physical_route_id)
        return road and not road.blocked

    def _family(self, worker, town):
        h = self.state.households.get(worker.family_uid)
        if not h or h.settlement_id != town.uid or worker.uid not in h.member_uids:
            return []
        members = [self.state.npcs.get(i) for i in h.member_uids]
        if len(members) > town.population - 5:
            return []
        for n in members:
            if not n or not n.alive or n.settlement_id != town.uid or n.family_uid != h.uid or n.migration_uid:
                return []
            if n.age >= 16 and not available(n):
                return []
            # A married couple or dependent child on a separate budget stays
            # together at home until their family circumstances change.
            for uid in [n.spouse_uid, *n.children]:
                kin = self.state.npcs.get(uid)
                if kin and kin.alive and (kin.age < 16 or uid == n.spouse_uid) and uid not in h.member_uids:
                    return []
        return members

    def _homes(self, settlement_id=None):
        # A newly materialized village can still have legacy aggregate homes
        # in the property ledger. Only current structures may take arrivals.
        physical = self.jobs.households.physicalization
        active = {}
        for uid in getattr(physical, "active_settlement_ids", ()):
            if settlement_id is None or uid == settlement_id:
                skeleton = physical.skeleton_for(uid)
                active[uid] = {s.uid for s in skeleton.structures if not s.destroyed} if skeleton else set()
        homes = defaultdict(list)
        for p in self.state.properties.values():
            if settlement_id is not None and p.settlement_id != settlement_id:
                continue
            if (p.kind == "home" and p.condition > 20
                    and (p.settlement_id not in active or p.uid in active[p.settlement_id])):
                homes[p.settlement_id].append(p)
        return homes

    @staticmethod
    def _housing(town, homes, count, reserved, incoming):
        if town.population + incoming[town.uid] + count > town.housing_capacity:
            return None
        choices = [p for p in homes[town.uid] if len(p.occupants) + reserved[p.uid] + count <= p.capacity]
        return min(choices, key=lambda p: (len(p.occupants), p.rent, p.uid), default=None)

    def match(self, vacancies, candidates, minute):
        """Local applicants have first refusal. Search only directed neighbors."""
        if not self.state.trade_routes:
            return
        held, inbound = Counter(), Counter()
        busy = set()
        for c in self.state.migration_cohorts.values():
            if c.status in {"traveling", "gathering"}:
                busy.add(c.origin)
                inbound[c.destination] += c.count
                if c.job:
                    held[c.job["home"]] += c.count
        homes = self._homes()
        links = defaultdict(list)
        for route in self.state.trade_routes.values():
            if route.destination in vacancies and route.danger < 65 and self._open(route):
                links[route.origin].append(route)
        for origin_id in sorted(links):
            if origin_id in busy:
                continue
            origin = self.state.settlements[origin_id]
            if origin.quarantine_level >= 80:
                continue
            for worker in candidates.get(origin_id, ()):
                members = self._family(worker, origin)
                if not members:
                    continue
                h = self.state.households[worker.family_uid]
                recent = h.budgets[-2:]
                if not (h.days_short >= 2 or len(recent) == 2 and all(
                        not r["workers"] and r["status"] != "secure" for r in recent)):
                    continue
                bids = []
                for route in links[origin_id]:
                    dest = self.state.settlements[route.destination]
                    if (not vacancies[dest.uid] or dest.quarantine_level >= 80 or dest.food_stress >= 60
                            or route.capacity < len(members)):
                        continue
                    house = self._housing(dest, homes, len(members), held, inbound)
                    food = daily_food_cost(self.jobs.households, dest)
                    if not house or not food:
                        continue
                    offer = vacancies[dest.uid][0]
                    net = 4 * offer["rate"] - food
                    if net < 0 or route.toll_copper > sum(n.wealth for n in members):
                        continue
                    bids.append(((-net, route.danger, route.travel_minutes, house.rent, dest.uid),
                                 route, house, offer))
                if not bids:
                    continue
                _, route, house, offer = min(bids, key=lambda b: b[0])
                vacancies[route.destination].remove(offer)
                held[house.uid] += len(members)
                inbound[route.destination] += len(members)
                uid = self.state.uid("migration")
                job = dict(offer, worker=worker.uid, family=h.uid, home=house.uid,
                           previous_home=h.home_id, returning=False)
                cohort = MigrationCohortState(uid, origin_id, route.destination, len(members),
                        "employment", minute, minute + 1440, "gathering",
                        npc_uids=[n.uid for n in members], route_id=route.uid, job=job)
                self.state.migration_cohorts[uid] = cohort
                self._depart(cohort, minute)
                break

    def _ready(self, cohort, town, members, minute):
        # Never abandon a carried shipment, interior transfer or reserved batch.
        ids = set(cohort.npc_uids)
        if any(d.carrier_uid in ids and d.status in {"assigned", "carried"}
               for table in (self.state.household_deliveries, self.state.workplace_shipments)
               for d in table.values()):
            return False
        if any(r.actor_uid in ids and r.status in {"reserved", "active"}
               for r in self.state.activity_reservations.values()):
            return False
        ready = True
        households = self.jobs.households
        for n in members:
            if (n.uid in self.state.interior_actors or n.z != 0 or
                    any(t.get(k) for t in n.tasks for k in ("trip_uid", "delivery_uid", "storage_task",
                        "commerce_task", "profession_task", "shipment_uid", "door_answer_uid"))):
                ready = False
                continue
            if not households.active_resident(n):
                continue
            target = households.commerce.market_position(town)
            if abs(n.x - target.x) + abs(n.y - target.y) <= 2:
                continue
            ready = False
            if not any(t.get("departure") for t in n.tasks):
                n.tasks = [dict(kind="move", x=target.x, y=target.y, z=0, physical_path=True,
                                departure=cohort.uid, schedule_goal="migrate"),
                           dict(kind="wait", duration_minutes=60, departure=cohort.uid)]
        return ready

    def _depart(self, cohort, minute):
        origin = self.state.settlements[cohort.origin]
        worker = self.state.npcs[cohort.job["worker"]]
        members = self._family(worker, origin)
        route = self.state.trade_routes.get(cohort.route_id)
        if (minute >= cohort.arrive_minute or not self._open(route) or route.danger >= 65
                or sorted(n.uid for n in members) != sorted(cohort.npc_uids)
                or route.toll_copper > sum(n.wealth for n in members)):
            cohort.status = "cancelled"
            for uid in cohort.npc_uids:
                n = self.state.npcs.get(uid)
                if n:
                    n.tasks[:] = [t for t in n.tasks if t.get("departure") != cohort.uid]
            return
        if not self._ready(cohort, origin, members, minute):
            return
        planner = self.jobs.economy.route_planner
        if route.toll_copper and planner:
            toll = planner.collect_toll(route.physical_route_id, route.toll_copper, origin.faction_id)
            debit_purses(members, toll, worker.uid)
            record_work_trade(self.state, worker, minute, "road_toll", toll, {})
        cohort.depart_minute = minute
        cohort.arrive_minute = minute + route.travel_minutes
        cohort.status = "traveling"
        origin.population -= len(members)
        for n in members:
            home = self.state.properties.get(n.home_id)
            if home and n.uid in home.occupants:
                home.occupants.remove(n.uid)
            n.migration_uid = cohort.uid
            n.settlement_id = n.home_id = n.home_room_id = n.bed_fixture_id = n.property_id = ""
            n.workplace_id = n.work_room_id = n.assigned_process_id = ""
            n.work_assignment_day = -1
            n.goal = "migrate"
            n.tasks.clear()
            self._index(n)
        h = self.state.households[worker.family_uid]
        h.settlement_id = h.home_id = ""
        h.storage_uids = []
        h.logistics_mode = "aggregate"
        self.jobs.announce("job_departure", f"{len(members)} left {origin.name} for paid "
                           f"{cohort.job['role']} work.", minute, origin, worker.uid, cohort.uid)

    def _index(self, npc):
        if self.jobs.migration.npc_index:
            self.jobs.migration.npc_index(npc)

    def process(self, minute):
        for c in self.state.migration_cohorts.values():
            if not c.job:
                continue
            if c.status == "gathering":
                self._depart(c, minute)
            elif c.status == "traveling" and c.arrive_minute <= minute:
                self._arrive(c, minute)

    def _arrive(self, c, minute):
        route = self.state.trade_routes.get(c.route_id)
        if not route:
            route = next((r for r in self.state.trade_routes.values()
                          if r.origin == c.origin and r.destination == c.destination), None)
        if not self._open(route) or route.capacity < c.count:
            c.arrive_minute = minute + 60
            return
        if route.uid != c.route_id:
            c.route_id = route.uid
            c.arrive_minute = minute + route.travel_minutes
            return
        dest = self.state.settlements[c.destination]
        job = c.job
        worker = self.state.npcs[job["worker"]]
        members = [self.state.npcs[u] for u in c.npc_uids if self.state.npcs[u].alive]
        if not members:
            c.status = "cancelled"
            for uid in c.npc_uids:
                self.state.npcs[uid].migration_uid = ""
            return
        homes = self._homes(dest.uid)
        site = next((p for p in homes[dest.uid] if p.uid == job["home"]), None)
        if not site or len(site.occupants) + len(members) > site.capacity:
            site = self._housing(dest, homes, len(members), Counter(), Counter())
        offer = self.jobs.offer(dest, job["employer"], minute, job["rate"])
        if (not job["returning"] and (not site or dest.population + len(members) > dest.housing_capacity
                or not offer or not worker.alive or worker.hp <= 40 or not dest.labor_pool.get("general", 0)
                or any(n.employer_id == job["employer"] and n.employment for n in self.state.npcs.values()))):
            back = next((r for r in self.state.trade_routes.values()
                         if r.origin == dest.uid and r.destination == c.origin), None)
            if not self._open(back):
                c.arrive_minute = minute + 60
                return
            self._traffic(route, minute)
            c.origin, c.destination = c.destination, c.origin
            c.route_id = back.uid
            job.update(returning=True, home=job["previous_home"])
            c.depart_minute, c.arrive_minute = minute, minute + back.travel_minutes
            self.jobs.announce("job_return", f"The vacancy or lodging in {dest.name} was no longer "
                               "available. The household started home.", minute, dest, worker.uid, c.uid)
            return
        positions = self._positions(dest, route, members, minute)
        if len(positions) < len(members):
            c.arrive_minute = minute + 60
            return
        self._traffic(route, minute)
        dest.population += len(members)
        c.status = "arrived"
        for uid in c.npc_uids:
            self.state.npcs[uid].migration_uid = ""
        for n, pos in zip(members, positions):
            n.settlement_id, n.faction_id = dest.uid, dest.faction_id
            n.x, n.y, n.z = pos.x, pos.y, 0
            n.fx = n.fy = 0.5
            n.goal = "work" if n.age >= 16 else "rest"
            if site:
                n.home_id = n.property_id = site.uid
                site.occupants.append(n.uid)
            self._index(n)
        if not job["returning"]:
            self.jobs.hire(dest, worker, offer, minute)
        physical = self.jobs.households.physicalization
        if self.population_binder and dest.uid in getattr(physical, "active_settlement_ids", ()):
            self.population_binder.bind_settlement(dest, reposition_unbound=False)
        self.jobs.households.sync(dest.uid)
        self.jobs.announce("job_arrival", f"{len(members)} reached {dest.name} "
                           f"{'after the return trip' if job['returning'] else 'for paid work'}.",
                           minute, dest, worker.uid, c.uid)

    def _traffic(self, route, minute):
        planner = self.jobs.economy.route_planner
        if planner:
            planner.record_usage(route.physical_route_id, minute, 1)

    def _positions(self, town, route, members, minute):
        physical = self.jobs.households.physicalization
        count = len(members)
        if town.uid not in getattr(physical, "active_settlement_ids", ()):
            return [WorldPos(town.x, town.y)] * count
        skeleton = physical.skeleton_for(town.uid)
        if not skeleton or not count:
            return []
        road = {tuple(p) for segment in skeleton.roads if segment.route_id == route.physical_route_id
                for p in segment.polyline}
        cells = sorted(skeleton.plan.gateway_cells, key=lambda p: tuple(p) not in road)
        cells.extend(skeleton.plan.common_cells)
        occupied = set()
        result = []
        for x, y in cells:
            if (x, y) in occupied:
                continue
            pos = WorldPos(x, y)
            if self.npc_system:
                can_enter = self.npc_system.movement_passable(members[len(result)], pos, minute)
            else:
                can_enter = physical.passable(pos, True)
            if can_enter:
                result.append(pos)
                occupied.add((x, y))
                if len(result) == count:
                    break
        return result
