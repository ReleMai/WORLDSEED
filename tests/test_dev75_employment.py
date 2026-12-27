"""Work must be timed, paid once, and preserve people and their possessions."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests import test_dev72_livelihoods as village
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.ai import NPCSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.employment import EmploymentSystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.migration import MigrationSystem
from worldseed.systems.npc_metabolism import body_for
from worldseed.systems.state import (ContainerState, LivingWorldState, NPCState, PropertyState,
                                    RouteInfrastructureState, SettlementState, TradeRouteState)
from worldseed.systems.workshop_accounts import open_day, workshop_summary
from worldseed.ui.household import budget_rows

DAY = 1440


class EmploymentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        village.VillageLivelihoodTests.setUpClass()
        cls.registry = village.VillageLivelihoodTests.registry

    def oven(self):
        f = village.VillageLivelihoodTests().fixture()
        f.proc = self.registry.settlement_processes["core:oven_grain"]
        f.town.stocks = {"core:wheat": 10, "core:wood": 10}
        f.town.prices = {"core:wheat": 2, "core:wood": 3, f.proc.priority_good: 35}
        f.town.labor_pool = {"general": 2, "cook": 1}
        f.town.unemployment = 2
        f.npc.work_assignment_day = 2
        f.npc.assigned_process_id = f.proc.id
        f.helper = NPCState("helper", "Robin", 33, "mason", [], -4, 0, 0, f.town.uid, "",
                            family_uid="worker", wealth=1, home_id="home:worker")
        f.state.npcs[f.helper.uid] = f.helper
        f.ai._index_npc(f.helper)
        site = f.npc.workplace_id
        f.state.properties[site] = PropertyState(site, f.town.uid, "workshop", f.npc.uid, 100, 5, 3)
        f.physical.frontage_for = lambda uid: WorldPos(2, 0) if uid == site else None
        f.households.attach_physicalization(f.physical)
        f.households.commerce = f.commerce
        f.households.sync()
        f.jobs = EmploymentSystem(f.economy, f.households, MigrationSystem(f.state, b"jobs", f.economy.history))
        for day in (0, 1):
            open_day(f.npc, day).update(sales=45, purchases=5, materials=5, labor=2, batches=1)
        f.state.clock_minute = 2 * DAY + 600
        return f

    def test_real_oven_receipts_fund_first_hire(self):
        f = self.oven()
        f.npc.workshop_days = []
        # Two paid sales must fund even the maximum 4 x 12c shift after costs.
        f.town.prices[f.proc.priority_good] = 42
        f.npc.work_assignment_day = -1
        f.state.clock_minute = 600
        f.state.npcs.pop(f.helper.uid)
        f.ai.rebuild_spatial_index()
        f.economy.ensure_work_assignments(f.town, 600)
        for minute in range(600, 1000):
            f.ai.tick_update(minute, WorldPos(0, 0))
            if f.town.stocks.get(f.proc.priority_good) == 2:
                break
        book = workshop_summary(f.npc, minute)
        self.assertEqual(book["batches"], 2)
        self.assertEqual(book["sales"], f.h.total_income)
        self.assertGreater(book["cash_profit"], 0)
        f.state.npcs[f.helper.uid] = f.helper
        f.ai.rebuild_spatial_index()
        f.economy.ensure_work_assignments(f.town, DAY)
        f.jobs.daily_update(DAY)
        self.assertEqual(f.helper.employer_id, f.npc.uid)
        self.assertGreaterEqual(book["operating_margin"], f.helper.employment["rate"] * 4)

    def test_real_walk_and_shift_pay_once_and_shorten_only_one_oven_lease(self):
        f = self.oven()
        minute = f.state.clock_minute
        helper = f.helper
        body = body_for(helper)
        f.jobs.daily_update(minute)
        f.jobs.daily_update(minute)
        self.assertEqual(helper.employer_id, f.npc.uid)
        self.assertEqual(f.town.labor_pool, {"general": 1, "cook": 1, "support": 1})
        self.assertEqual(f.town.unemployment, 1)
        wage = helper.employment["rate"]
        before_cash = f.npc.wealth
        before_town = f.town.wealth
        before_profit = workshop_summary(f.npc, minute)
        f.ai.generate_plan(helper, f.town, minute, "work")
        order = helper.tasks[-1]
        self.assertEqual(order["action"], "hired_shift")
        for at in range(minute, minute + 20):
            f.ai.execute_tick(helper, f.town, at, WorldPos(0,0))
            if "started_minute" in order:
                break
        self.assertLessEqual(abs(helper.x - 2) + abs(helper.y), 1)
        start = order["started_minute"]
        f.ai.execute_tick(helper, f.town, start + 59, WorldPos(0,0))
        self.assertEqual(helper.wealth, 1)
        f.ai.execute_tick(helper, f.town, start + 60, WorldPos(0,0))
        self.assertFalse(f.jobs.complete(helper, f.town, order, start + 61))
        self.assertEqual((helper.wealth, f.npc.wealth), (1 + wage, before_cash - wage))
        self.assertEqual(body["effort"], 30)
        self.assertEqual(f.h.total_spent, wage)
        home = f.state.households[helper.family_uid]
        self.assertEqual(home.total_income, wage)
        after = workshop_summary(f.npc, minute)
        self.assertEqual(after["payroll"], wage)
        for k in ("cash_profit", "operating_margin"):
            self.assertEqual(after[k], before_profit[k] - wage)
        self.assertEqual(f.households._pay_prior_work(home, 3*DAY), 1)
        self.assertEqual((helper.wealth, f.town.wealth), (1 + wage, before_town))
        self.assertEqual(f.jobs.plan(helper, f.town, start + 62), [])
        base = f.professions._minutes(f.npc, f.proc)
        plan = f.professions._workshop_plan(f.npc, f.town, start + 63, f.proc)
        lease = next(t for t in plan if t.get("on_complete") == "profession_process")
        self.assertLess(lease["workshop_minutes"], base)
        self.assertEqual(workshop_summary(f.npc, minute)["assisted"], 1)
        self.assertEqual(f.town.stocks["core:wheat"], 10)
        self.assertNotIn(f.proc.priority_good, f.npc.inventory)

    def test_workshop_rechecks_cash_and_lays_off_on_loss(self):
        f = self.oven()
        minute = f.state.clock_minute
        f.jobs.daily_update(minute)
        task = f.jobs.plan(f.helper, f.town, minute)[1]
        task["started_minute"] = minute
        self.assertFalse(f.jobs.complete(f.helper, f.town, task, minute + 65))
        f.helper.x = 2
        f.npc.wealth = 0
        self.assertFalse(f.jobs.complete(f.helper, f.town, task, minute + 65))
        self.assertEqual(f.helper.wealth, 1)
        f.npc.wealth = 100
        open_day(f.npc, 2).update(materials=12, batches=1)
        f.jobs.daily_update(3*DAY)
        self.assertFalse(f.helper.employment)
        self.assertFalse(f.helper.employer_id)

    def test_no_hiring_without_capacity_profit_or_unassigned_adult(self):
        for failure in ("minor", "claimed", "full", "broken", "unprofitable", "kin"):
            f = self.oven()
            if failure == "minor": f.helper.age = 15
            if failure == "claimed": f.helper.assigned_process_id = "core:stonecut"
            if failure == "full": f.town.labor_pool["general"] = 0
            if failure == "broken": f.state.properties[f.npc.workplace_id].condition = 0
            if failure == "unprofitable": f.npc.workshop_days[-1]["sales"] = 0
            if failure == "kin": f.helper.family_uid = f.npc.family_uid
            f.jobs.daily_update(f.state.clock_minute)
            self.assertFalse(f.helper.employment, failure)

    def test_terms_roundtrip_migrate_validate_and_respect_discovery(self):
        f = self.oven()
        f.jobs.daily_update(f.state.clock_minute)
        f.helper.x = 0
        sim = SimpleNamespace(state=f.state, registry=self.registry, visible_tiles_set={"0,0,0"},
            settlement_physicalization=SimpleNamespace(shell_at=lambda p: None, cell_at=lambda p: None))
        self.assertFalse(budget_rows(sim, f.helper))
        f.state.introduced_npcs = [f.helper.uid]
        f.state.discovered_npcs = [f.helper.uid]
        before = deepcopy(f.state.to_dict())
        self.assertIn("Local workshop", dict(budget_rows(sim, f.helper))["Employer"])
        self.assertEqual(f.state.to_dict(), before)
        worker = before["npcs"][f.helper.uid]
        self.assertEqual(LivingWorldState.from_dict(before).npcs[f.helper.uid].employment, f.helper.employment)
        worker["employment"]["rate"] = -2
        self.assertIn("invalid employment terms: helper", validate_sim_state(before))
        del worker["employment"]
        old = before["npcs"][f.npc.uid]["workshop_days"][0]
        for k in ("payroll", "help_hours", "assisted"):
            old.pop(k)
        self.assertFalse(LivingWorldState.from_dict(before).npcs[f.helper.uid].employment)
        self.assertFalse(any("invalid workshop" in i for i in validate_sim_state(before)))

    def market(self, state=None):
        if state is None:
            state = LivingWorldState()
            a = SettlementState("A", "West", 0, 0, 0, 0, 18, "", "", "", housing_capacity=22)
            b = SettlementState("B", "East", 1, 0, 530, 2, 20, "", "", "", housing_capacity=25,
                                market_load=20, stocks={"core:bread": 100})
            state.settlements = {t.uid:t for t in (a,b)}
            for t in (a, b):
                t.labor_pool = {"general": 2}
            state.properties = {"west": PropertyState("west","A","home","Robin",50,1,3,["Robin","Child"]),
                                "east": PropertyState("east","B","home","B",50,1,3)}
            state.containers["old"] = ContainerState("old", 1, 0, 0, "Robin", 10000, 10000,
                                      kind="property", property_id="west", settlement_id="A", items={"core:wood":1})
            state.containers["new"] = ContainerState("new", 530, 0, 0, "B", 10000, 10000,
                                      kind="property", property_id="east", settlement_id="B")
            state.npcs["Robin"] = NPCState("Robin","Robin",26,"mason",[],0,0,0,"A","",home_id="west",
                family_uid="family", wealth=5, children=["Child"], inventory={"core:bread": 1})
            state.npcs["Child"] = NPCState("Child","Child",7,"child",[],1,0,0,"A","",home_id="west",
                family_uid="family", wealth=1, parents=["Robin"])
            state.route_infrastructure["road"] = RouteInfrastructureState("road")
            for a,b in ("AB","BA"):
                state.trade_routes[a+b] = TradeRouteState(a+b, a,b,1,10,5,travel_minutes=300,physical_route_id="road")
        hist = HistorySystem(state)
        econ = EconomySystem(state,self.registry,b"jobs",hist)
        econ.update_prices()
        h = HouseholdEconomySystem(state,b"jobs",self.registry,econ)
        h.sync()
        h.commerce = SimpleNamespace(market_position=lambda town:WorldPos(town.x,town.y))
        state.households["family"].days_short = 3
        ai = NPCSystem(state,b"jobs",hist)
        migration = MigrationSystem(state,b"jobs",hist)
        migration.npc_index = ai._index_npc
        jobs = EmploymentSystem(econ,h,migration)
        return SimpleNamespace(state=state, ai=ai, jobs=jobs, worker=state.npcs["Robin"], h=h,
            origin=state.settlements["A"], dest=state.settlements["B"], migration=migration)

    def test_market_opening_moves_intact_family_with_real_journey_and_rechecks_road(self):
        f = self.market()
        f.jobs.daily_update(2*DAY)
        c, = f.state.migration_cohorts.values()
        self.assertEqual((c.route_id,c.status,c.count,c.wealth),("AB","traveling",2,0))
        self.assertFalse(f.ai.nearby_npcs(WorldPos(0,0),3))
        self.assertEqual((f.origin.population,f.dest.population),(16,20))
        self.assertEqual(f.state.properties["west"].occupants, [])
        self.assertEqual(f.state.properties["west"].owner_uid, "Robin")
        self.assertEqual(f.state.households["family"].storage_uids, [])
        raw = f.state.to_dict()
        self.assertFalse([i for i in validate_sim_state(raw) if "journey" in i or "traveling" in i or "employment" in i])
        f = self.market(LivingWorldState.from_dict(raw))
        raw["npcs"]["Child"]["migration_uid"] = ""
        self.assertTrue(any("traveling household" in i for i in validate_sim_state(raw)))
        f.migration.process(c.arrive_minute - 1)
        self.assertFalse(f.worker.settlement_id)
        f.state.route_infrastructure["road"].blocked = True
        f.migration.process(c.arrive_minute)
        self.assertEqual(f.dest.population,20)
        f.state.route_infrastructure["road"].blocked = False
        at = c.arrive_minute + 60
        f.migration.process(at)
        f.migration.process(at)
        self.assertEqual((f.origin.population,f.dest.population),(16,22))
        self.assertEqual(f.worker.employer_id,"B")
        self.assertEqual(f.worker.occupation,"mason")
        self.assertEqual(f.dest.labor_pool, {"general":1,"support":1})
        self.assertEqual(f.state.properties["east"].occupants, ["Child","Robin"])
        self.assertEqual(f.state.households["family"].storage_uids, ["new"])
        self.assertEqual(f.state.containers["old"].items, {"core:wood":1})
        self.assertFalse(f.state.containers["new"].items)
        self.assertEqual(f.worker.inventory, {"core:bread":1})
        self.assertEqual(len(f.ai.nearby_npcs(WorldPos(530,2),2)),2)
        task = f.jobs.plan(f.worker, f.dest, at)[1]
        task["started_minute"] = at
        self.assertTrue(f.jobs.complete(f.worker, f.dest, task, at+60))
        self.assertEqual(f.dest.market_load, 18)
        self.assertGreater(f.worker.wealth,5)
        self.assertEqual(f.dest.wealth+f.worker.wealth,505)

    def test_arrival_waits_for_clear_matching_gateway_and_places_family_apart(self):
        f = self.market()
        f.jobs.daily_update(0)
        c, = f.state.migration_cohorts.values()
        plan = SimpleNamespace(gateway_cells=[(4, 0), (8, 0), (7, 0)], common_cells=[(5, 0)])
        road = SimpleNamespace(route_id="road", polyline=[(7, 0), (8, 0)])
        home = SimpleNamespace(uid="east", destroyed=False)
        skeleton = SimpleNamespace(plan=plan, roads=[road], structures=[home])
        f.h.physicalization = SimpleNamespace(active_settlement_ids={"B"}, skeleton_for=lambda uid: skeleton)
        clear = {4}
        f.jobs.moves.npc_system = SimpleNamespace(movement_passable=lambda n, p, m: p.x in clear)
        f.migration.process(300)
        self.assertEqual(c.status, "traveling")
        self.assertEqual(f.dest.population, 20)
        clear.add(8)
        f.migration.process(360)
        self.assertEqual(c.status, "arrived")
        self.assertEqual([f.state.npcs[uid].x for uid in c.npc_uids], [8, 4])

    def test_failed_offer_sends_family_home_on_a_second_leg(self):
        f = self.market()
        f.jobs.daily_update(0)
        c, = f.state.migration_cohorts.values()
        f.dest.market_load = 0
        f.migration.process(300)
        self.assertEqual((c.route_id, c.status, c.arrive_minute), ("BA","traveling",600))
        self.assertEqual(f.origin.population + f.dest.population, 36)
        f.migration.process(600)
        self.assertEqual(f.origin.population + f.dest.population, 38)
        self.assertEqual(f.worker.home_id,"west")
        self.assertFalse(f.worker.employment)
        self.assertEqual(f.worker.wealth,5)

    def test_room_footing_cash_and_inflight_cargo_gate_relocation(self):
        for cause in ("beds","housing","danger","road","money","delivery","interior","child","employment"):
            f = self.market()
            if cause=="beds": f.state.properties["east"].capacity = 1
            if cause=="housing": f.dest.housing_capacity = 21
            if cause=="danger": f.state.trade_routes["AB"].danger = 90
            if cause=="road": f.state.route_infrastructure["road"].blocked = True
            if cause=="money": f.dest.wealth = 0
            if cause=="delivery": f.worker.tasks = [{"kind":"move","delivery_uid":"cargo"}]
            if cause=="interior": f.state.interior_actors["Robin"] = object()
            if cause=="child": f.state.npcs["Child"].family_uid = "other"
            if cause=="employment": f.worker.assigned_process_id="core:woodcraft"
            f.jobs.daily_update(0)
            self.assertEqual(f.origin.population,18,cause)
            self.assertFalse(f.worker.migration_uid,cause)
            if cause=="delivery":
                self.assertEqual(f.worker.tasks[0]["delivery_uid"],"cargo")
                f.worker.tasks.clear()
                f.migration.process(60)
                self.assertTrue(f.worker.migration_uid)
