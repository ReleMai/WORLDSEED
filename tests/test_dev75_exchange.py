"""Merchant orders below the bulk threshold use real workshop needs and cash."""
import unittest

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.economy import EconomySystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.state import (LaborReservationState, LivingWorldState, RouteInfrastructureState,
                                    SettlementState, TradeRouteState)

ORE = "core:iron_ore"
COAL = "core:coal"
DAY = 1440


class ExchangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = s = LivingWorldState(clock_minute=4 * DAY)
        self.e = EconomySystem(s, self.registry, b"small-orders", HistorySystem(s))
        self.source = a = SettlementState("A", "West", 0, 0, 0, 0, 46, "", "", "",
                                            stocks={ORE: 24}, labor_pool={"merchant": 1})
        self.buyer = b = SettlementState("B", "East", 1, 0, 512, 0, 95, "", "", "",
                                           wealth=1200, stocks={ORE: 0, COAL: 2})
        s.settlements = {a.uid: a, b.uid: b}
        self.route = TradeRouteState("ab", a.uid, b.uid, 1, 0, 15, travel_minutes=400,
                                      physical_route_id="road")
        s.route_infrastructure["road"] = RouteInfrastructureState("road")
        s.trade_routes[self.route.uid] = self.route
        s.labor_reservations["smith"] = LaborReservationState(
            "smith", b.uid, "core:iron_smelt", "smith", 2, 3)
        self.e.update_prices()
        for day in (2, 3, 4):
            self.e._record_market_history(day * DAY)

    def test_recent_order_finances_smelting_without_a_bulk_surplus(self):
        a, b, s = self.source, self.buyer, self.state
        self.assertLess(a.stocks[ORE], self.e.targets[ORE])
        cash = a.wealth + b.wealth
        self.e._create_caravans(4 * DAY)
        self.e._create_caravans(4 * DAY + 30)
        c, = s.caravans.values()
        self.assertEqual(c.goods, {ORE: 4})
        self.assertEqual(c.route_id, "ab")
        self.assertEqual((a.stocks[ORE], b.stocks[ORE], b.wealth), (20, 0, 1200))
        # Reload on the road. Settlement, charges and actual smelting occur once.
        saved = LivingWorldState.from_dict(s.to_dict())
        economy = EconomySystem(saved, self.registry, b"small-orders", HistorySystem(saved))
        a, b = saved.settlements.values()
        for _ in range(2):
            economy.process_caravans(c.arrive_minute)
        self.assertEqual(a.wealth + b.wealth, cash)
        self.assertEqual(b.wealth, 1200 - 4 * 56)
        self.assertEqual((b.stocks[ORE], b.stocks[COAL]), (4, 2))
        proc = self.registry.settlement_processes["core:iron_smelt"]
        self.assertEqual(economy._run_process(b, proc, 4), 2)
        self.assertEqual((b.stocks[ORE], b.stocks[COAL], b.stocks["core:iron_bloom"]), (0, 0, 2))

    def test_cash_limit_and_competing_sellers_protect_one_buyer(self):
        s, b = self.state, self.buyer
        b.wealth = 600
        other = SettlementState("C", "South", 0, 1, 0, 512, 60, "", "", "", stocks={ORE: 25},
                                labor_pool={"merchant": 1}, market_history=self.source.market_history)
        s.settlements[other.uid] = other
        s.trade_routes["cb"] = TradeRouteState("cb", other.uid, b.uid, 1, 0, 15, travel_minutes=400)
        self.e.update_prices()
        self.e._create_caravans(4 * DAY)
        self.e._create_caravans(4 * DAY + 1)
        c, = s.caravans.values()
        self.assertEqual(c.goods, {ORE: 2})
        self.assertEqual(c.goods[ORE] + self.source.stocks[ORE] + other.stocks[ORE], 49)
        self.e.process_caravans(c.arrive_minute)
        self.assertGreaterEqual(b.wealth, 600 * 4 // 5)

    def test_one_off_windfall_expired_or_unprofitable_order_stays_home(self):
        for reason in ("source", "windfall", "stale", "expired", "local_work", "merchant",
                       "buyer", "cash", "food", "toll", "blocked", "risk"):
            with self.subTest(reason=reason):
                self.setUp()
                s, a, b = self.state, self.source, self.buyer
                if reason == "source": a.stocks[ORE] = 20
                if reason == "windfall": a.market_history[ORE][-2][2] = 2
                if reason == "stale": a.market_history[ORE][0][0] = 0
                if reason == "expired": s.labor_reservations["smith"].assigned_day = 1
                if reason == "local_work":
                    s.labor_reservations["home"] = LaborReservationState(
                        "home", a.uid, "core:iron_smelt", "smith", 12, 4)
                if reason == "merchant": a.labor_pool.clear()
                if reason == "buyer": b.stocks[ORE] = 4
                if reason == "cash": b.wealth = 25
                if reason == "food": b.food_stress = 60
                if reason == "toll": self.route.toll_copper = 180
                if reason == "blocked": s.route_infrastructure["road"].blocked = True
                if reason == "risk": self.route.danger = 80
                before = dict(a.stocks)
                self.e._create_caravans(4 * DAY)
                self.assertFalse(s.caravans)
                self.assertEqual(a.stocks, before)

    def test_no_discounted_food_or_seed_shipments_from_workshop_orders(self):
        a, b, s = self.source, self.buyer, self.state
        s.labor_reservations.clear()
        for proc_id in ("core:grain_milling", "core:field_cabbage"):
            proc = self.registry.settlement_processes[proc_id]
            s.labor_reservations[proc_id] = LaborReservationState(
                proc_id, b.uid, proc.id, proc.occupation, 5, 4)
            for iid in proc.inputs:
                a.stocks[iid] = self.e.targets.get(iid, 30)
                a.market_history[iid] = [[day * DAY, 1, a.stocks[iid]] for day in (2, 3, 4)]
        self.e.update_prices()
        self.e._create_caravans(4 * DAY)
        self.assertFalse(s.caravans)
