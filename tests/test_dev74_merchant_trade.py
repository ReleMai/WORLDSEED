"""Generated markets and controlled settlement of in-transit cargo."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.market_fixture import MARKET_SEED, populate_markets
from tests.test_homestead_safety import prepared_engine
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.persistence.database import WorldDatabase
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.economy import EconomySystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.state import CaravanState, LivingWorldState, RouteInfrastructureState, SettlementState, TradeRouteState
from worldseed.world.generator import WorldGenerator
from worldseed.world.region_blocks import RegionBlockPlanner
from worldseed.world.world import World

BREAD = "core:bread"


class MerchantTrafficTests(unittest.TestCase):
    def setUp(self):
        self.registry = ContentRegistry.load(DATA_DIR)
        self.state = LivingWorldState()
        self.seed = MARKET_SEED
        self.econ = EconomySystem(self.state, self.registry, self.seed, HistorySystem(self.state))

    def total(self, good):
        return (sum(t.stocks.get(good, 0) for t in self.state.settlements.values()) +
                sum(c.goods.get(good, 0) for c in self.state.caravans.values() if c.status == "traveling"))

    def copper(self):
        return (sum(t.wealth for t in self.state.settlements.values()) +
                sum(f.treasury for f in self.state.factions.values()))

    def test_generated_markets_replenish_shortages_on_the_real_roads(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = WorldDatabase.create(Path(folder.name) / "trade.db", "trade", self.seed.hex())
        self.addCleanup(db.close)
        world = World(WorldGenerator(self.seed, self.registry), self.registry, db)
        regions = RegionBlockPlanner(world)
        gen = ProceduralSocietyGenerator(self.seed, self.registry, regions)
        # Probe three actual site coordinates. Only the stock shock is artificial.
        populate_markets(self.state, gen, (1, 2, 4))
        planner = RoutePlanner(world, self.state, regions)
        self.econ.attach_route_planner(planner)
        self.econ._ensure_routes(1440)
        plans = {p.uid for p in planner.active_plans()}
        self.assertGreaterEqual(len(plans), 2)
        a, b, supplier = self.state.settlements.values()
        # The 970-person supplier now retains 324 portions. Check both
        # the protected stock and a real exportable surplus of 210 loaves.
        reserve = self.econ._food_need_for_population(supplier.population)
        for town in (a, b, supplier):
            town.stocks = {BREAD: reserve if town is supplier else 0}
            self.econ._build_labor_pool(town)
        self.econ.update_prices()
        initial = self.copper()
        self.econ._create_caravans(0)
        self.assertFalse(self.state.caravans)
        self.assertEqual(self.total(BREAD),reserve)
        self.assertEqual(self.copper(),initial)
        supply = reserve + 210
        supplier.stocks[BREAD] = supply
        self.econ.update_prices()
        scarce = a.prices[BREAD]
        for day in range(1, 7):
            self.econ._create_caravans(1440 * day)
            self.assertEqual(self.total(BREAD), supply)
            self.econ.process_caravans(1440 * (day + 1))
            self.assertEqual(self.total(BREAD), supply)
            self.assertGreaterEqual(supplier.stocks[BREAD],reserve)
            self.assertEqual(self.copper(), initial)
        for town in (a, b):
            self.assertGreater(town.stocks[BREAD], 0)
            self.assertLess(town.prices[BREAD], scarce)
            self.assertGreaterEqual(town.wealth, 0)
        shipments = list(self.state.caravans.values())
        self.assertGreaterEqual(len(shipments), 2)
        # A sixth-day departure can take more than a day on the actual route.
        self.econ.process_caravans(max(c.arrive_minute for c in shipments))
        self.assertEqual(self.total(BREAD),supply)
        self.assertEqual(self.copper(),initial)
        for c in shipments:
            self.assertIn(self.state.trade_routes[c.route_id].physical_route_id, plans)
            self.assertEqual(c.status, "arrived")
            self.assertGreater(c.wealth + c.toll_paid, 0)
        self.assertEqual(sum(r.traffic for r in self.state.route_infrastructure.values()), len(shipments))

    def test_simultaneous_claims_partial_payment_and_return_after_reload(self):
        for index, uid in enumerate(("A", "B", "C")):
            self.state.settlements[uid] = SettlementState(
                uid, uid, index, 0, index * 512, 0, 60, "", "", "",
                wealth=500 if uid == "C" else 0, stocks={BREAD: 0 if uid == "C" else 100})
        for a, b in ("AC", "BC", "CA", "CB"):
            self.state.trade_routes[a+b] = TradeRouteState(a+b, a, b, 1, 0, 7, travel_minutes=120)
        self.econ.update_prices()
        self.econ._create_caravans(0)
        self.econ._create_caravans(30)
        self.assertEqual([c.goods[BREAD] for c in self.state.caravans.values()], [7, 4])
        self.assertEqual(self.total(BREAD), 200)
        # Both are due at minute 120. The treasury spent most of its money
        # elsewhere and can now buy only two of the eleven ordered loaves.
        self.state.settlements["C"].wealth = 92
        self.econ.process_caravans(120)
        self.assertEqual(self.state.settlements["C"].stocks[BREAD], 2)
        self.assertEqual(self.state.settlements["C"].wealth, 4)
        self.assertEqual(self.copper(), 92)
        self.assertEqual(self.total(BREAD), 200)
        returning = [c for c in self.state.caravans.values() if c.returning]
        self.assertEqual(sum(c.goods[BREAD] for c in returning), 9)
        self.assertEqual({c.route_id for c in returning}, {"CA", "CB"})
        raw = self.state.to_dict()
        del raw["caravans"][next(iter(raw["caravans"]))]["returning"]
        self.state = LivingWorldState.from_dict(raw)
        raw["caravans"][returning[0].uid]["returning"] = "no"
        self.assertIn("invalid caravan return flag: " + returning[0].uid, validate_sim_state(raw))
        econ = EconomySystem(self.state, self.registry, self.seed, HistorySystem(self.state))
        econ.process_caravans(239)
        self.assertEqual(self.state.settlements["B"].stocks[BREAD], 96)
        econ.process_caravans(240)
        econ.process_caravans(240)
        self.assertEqual([t.stocks[BREAD] for t in self.state.settlements.values()], [98, 100, 2])
        self.assertEqual(self.copper(), 92)
        self.assertEqual(self.total(BREAD), 200)
        econ.process_caravans(32 * 1440)
        self.assertFalse(self.state.caravans)

    def test_rejected_goods_wait_for_repairs_and_cannot_cross_a_deleted_route(self):
        for i, uid in enumerate(("A", "B")):
            self.state.settlements[uid] = SettlementState(uid, uid, i, 0, i * 512, 0, 40, "", "", "")
        self.state.trade_routes["BA"] = TradeRouteState("BA", "B", "A", 1, 0, 5, physical_route_id="road")
        road = self.state.route_infrastructure["road"] = RouteInfrastructureState("road", blocked=True)
        first = CaravanState("one", "B", "A", {BREAD: 2}, 0, 0, 120, route_id="BA", returning=True)
        second = CaravanState("two", "B", "A", {BREAD: 3}, 0, 0, 240, route_id="BA", returning=True)
        self.state.caravans = {"one": first, "two": second}
        self.econ.process_caravans(120)
        self.assertEqual(first.status, "traveling")
        self.assertGreater(first.arrive_minute, 120)
        self.assertEqual(self.total(BREAD), 5)
        road.blocked = False
        self.econ.process_caravans(180)
        self.assertEqual(first.status, "arrived")
        self.assertEqual(self.state.settlements["A"].stocks[BREAD], 2)
        self.state.trade_routes.clear()
        self.econ.process_caravans(240)
        self.assertEqual(second.status, "lost")
        self.assertEqual(self.total(BREAD) + second.goods[BREAD], 5)
        self.assertEqual(self.copper(), 1000)

    def test_offline_summary_counts_arrival_even_when_a_return_leaves(self):
        sim, _ = prepared_engine(self)
        state = sim.state
        for i, uid in enumerate(("A", "B")):
            state.settlements[uid] = SettlementState(uid, uid, i, 0, i * 512, 0, 40, "", "", "", wealth=0)
        for a, b in ("AB", "BA"):
            state.trade_routes[a+b] = TradeRouteState(a+b, a, b, 1, 0, 5, travel_minutes=120)
        now = sim.clock.minute
        state.caravans["out"] = CaravanState("out", "A", "B", {BREAD: 3}, 0, now, now + 90, route_id="AB")
        self.assertEqual(sim.advance_offline(90, "safe")["arrivals"], 1)
        self.assertEqual(state.settlements["B"].stocks.get(BREAD, 0), 0)
        self.assertEqual(sim.advance_offline(120, "safe")["arrivals"], 1)
        self.assertEqual(state.settlements["A"].stocks[BREAD], 3)
