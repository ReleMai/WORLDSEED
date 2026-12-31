"""A merchant owns the hull, not the buyer's prepaid cargo."""
import sys
import unittest
from types import SimpleNamespace

from tests.test_blood_markets import fixture, ORE
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems import ocean_trade
from worldseed.systems.family_estates import EstateLedger
from worldseed.systems.fleet_state import valid_fleet
from worldseed.systems.meal_quality import mark, validate
from worldseed.systems.ocean_routes import OceanLane
from worldseed.systems.regional_markets import EXPORT, SAIL, calculate, inbound
from worldseed.systems.state import LivingWorldState, NPCState, HouseholdState
from worldseed.ui.town_accounts import town_accounts

WOOD, FIBER, CORD, BREAD = "core:wood", "core:fiber", "core:plant_cordage", "core:bread"


def market(reg):
    sim = fixture(reg)
    e, s = sim.economy, sim.state
    s.trade_routes.clear()
    a, c = s.settlements["A"], s.settlements["C"]
    a.stocks.update({WOOD: 12, FIBER: 4})
    a.labor_pool = {"general": 4}
    a.founding_population = a.population
    owner = NPCState("npc:1", "Nasrin", 36, "merchant", [], 0, 0, 0, "C", "east",
                     wealth=5000, family_uid="family:1", skills={"trading": 6})
    s.npcs[owner.uid] = owner
    s.households[owner.family_uid] = HouseholdState(owner.family_uid, "C", [owner.uid])
    sim.owner = owner
    sim.merchants = {"C": [owner]}
    e.update_prices()
    a.prices[ORE], c.prices[ORE] = 3, 18
    east = OceanLane("A", "C", "sea:ac", ((1, 2), (2, 2)), 5, 60)
    west = OceanLane("C", "A", "sea:ac", east.cells[::-1], 5, 60)
    sim.storm = 0
    sim.opened = True
    e.weather = SimpleNamespace(at=lambda *args: {"storm_intensity": sim.storm})
    e.route_planner = SimpleNamespace(ocean_lanes=lambda: (east, west),
        ocean_lane=lambda a, b: east if a == "A" else west, ocean_open=lambda lane: sim.opened)
    return sim


def money(state):
    return (sum(t.wealth for t in state.settlements.values())
            + sum(n.wealth for n in state.npcs.values())
            + sum(s.escrow for s in state.merchant_ships.values()))


def start(sim):
    ocean_trade.dispatch(sim.economy, 0, sim.merchants)
    ship, = sim.state.merchant_ships.values()
    return ship


def replay(sim):
    e, s = sim.economy, sim.state
    snapshots = []
    ship = start(sim)
    snapshots.append(s.to_dict())
    for minute, storm, opened in [(60, 70, True), (120, 0, False), (180, 10, True), (300, 0, True)]:
        sim.storm, sim.opened = storm, opened
        e.process_caravans(minute)
        snapshots.append(s.to_dict())
    s.settlements["A"].stocks[WOOD] = 0
    ocean_trade.dispatch(e, 1440, sim.merchants)
    snapshots.append(s.to_dict())
    e.process_caravans(1680)
    snapshots.append(s.to_dict())
    return snapshots


class FleetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def test_foreign_commission_holds_and_credits_only_on_delivery(self):
        sim = market(self.reg)
        e, s = sim.economy, sim.state
        a, c = s.settlements["A"], s.settlements["C"]
        before = money(s)
        ship = start(sim)
        self.assertEqual(e.passing_ships, {(1, 2, 0): ship.uid})
        qty, escrow, fee = ship.goods[ORE], ship.escrow, ship.commission
        self.assertEqual(ship.owner_uid, sim.owner.uid)
        self.assertEqual((a.stocks[WOOD], a.stocks[FIBER]), (6, 2))
        self.assertEqual((a.labor_pool["general"], a.labor_pool["sailor"]), (3, 1))
        self.assertEqual((a.stocks[ORE]+qty, inbound(s)["C", ORE], c.wealth+escrow), (140, qty, 5000))
        self.assertEqual(money(s), before)
        self.assertEqual(c.market_load, 0)
        self.assertLess(sim.owner.wealth, 5000)
        sim.storm = 55
        e.process_caravans(60)
        self.assertTrue(ship.held)
        sim.storm = 0
        c.quarantine_level = 95
        e.process_caravans(120)
        self.assertEqual((ship.progress, ship.escrow, ship.goods[ORE]), (0, escrow, qty))
        c.quarantine_level = 0
        e.process_caravans(180)
        self.assertGreater(ship.progress, 0)
        saved = s.to_dict()
        self.assertEqual(LivingWorldState.from_dict(saved).merchant_ships[ship.uid], ship)
        e.process_caravans(180)
        self.assertEqual(s.to_dict(), saved)
        e.process_caravans(300)
        e.process_caravans(360)
        self.assertEqual(e.passing_ships, {})
        self.assertEqual(c.market_load, min(24, qty))
        self.assertEqual((c.stocks[ORE], ship.deliveries, ship.fees, ship.port), (qty, 1, fee, "C"))
        self.assertEqual((ship.escrow, ship.goods, money(s)), (0, {}, before))
        family = s.households[sim.owner.family_uid]
        self.assertEqual(family.total_income, fee)
        self.assertEqual(sim.owner.wealth, 5000-family.total_spent+fee)
        self.assertEqual(inbound(s)["C", ORE], 0)
        e.route_planner.ocean_lanes = lambda: ()
        ocean_trade.dispatch(e, 1440, {})
        self.assertEqual((ship.destination, ship.goods, ship.escrow), ("A", {}, 0))
        e.process_caravans(1680)
        self.assertEqual((ship.port, ship.deliveries, ship.condition), ("A", 1, 92))

    def test_reserves_guard_launch_and_second_owner_competes_for_remaining_stock(self):
        for missing in ("crew", "copper", "timber", "owner", "demand", "channel", "profit"):
            with self.subTest(missing):
                sim = market(self.reg)
                s = sim.state
                a, c = s.settlements["A"], s.settlements["C"]
                if missing == "crew":
                    a.labor_pool["general"] = 0
                elif missing == "copper":
                    c.wealth = 0
                elif missing == "timber":
                    a.stocks[WOOD] = 5
                elif missing == "owner":
                    sim.owner.wealth = 1
                elif missing == "demand":
                    c.stocks[ORE] = 500
                elif missing == "profit":
                    c.prices[ORE] = 3
                else:
                    sim.opened = False
                before = s.to_dict()
                ocean_trade.dispatch(sim.economy, 0, sim.merchants)
                self.assertEqual(before, s.to_dict())
        sim = market(self.reg)
        s = sim.state
        start(sim)
        rival = NPCState("npc:2", "Barin", 39, "merchant", [], 0, 0, 0, "A", "west", wealth=900)
        s.npcs[rival.uid] = rival
        sim.merchants["A"] = [rival]
        ocean_trade.dispatch(sim.economy, 1440, sim.merchants)
        self.assertEqual({ship.owner_uid for ship in s.merchant_ships.values()}, {sim.owner.uid, rival.uid})
        self.assertLessEqual(inbound(s)["C", ORE], sim.economy.targets[ORE])

    def test_meal_grades_and_paid_return_load(self):
        sim = market(self.reg)
        s, e = sim.state, sim.economy
        ship = start(sim)
        e.process_caravans(300)
        c = s.settlements["C"]
        c.stocks[BREAD] = 190
        c.prices[BREAD], s.settlements["A"].prices[BREAD] = 1, 30
        s.settlements["A"].stocks[WOOD] = 0
        mark(s, "C", BREAD, 3, 95)
        ocean_trade.dispatch(e, 1440, sim.merchants)
        self.assertGreaterEqual(ship.goods[BREAD], 3)
        self.assertFalse(validate(s.to_dict()))
        self.assertEqual(s.meal_grades[ship.uid][BREAD], {"95": 3})
        e.process_caravans(1680)
        self.assertEqual(s.meal_grades["A"][BREAD], {"95": 3})
        self.assertEqual((ship.deliveries, ship.port), (2, "A"))
        self.assertNotIn(ship.uid, s.meal_grades)

    def test_owner_succession_refit_and_read_only_register(self):
        sim = market(self.reg)
        s, e = sim.state, sim.economy
        ship = start(sim)
        heir = NPCState("npc:2", "Tess", 25, "merchant", [], 0, 0, 0, "A", "west", wealth=400)
        s.npcs[heir.uid] = heir
        original = (ship.goods.copy(), ship.escrow)
        EstateLedger(s, e.history)._transfer(sim.owner, [heir], 30)
        self.assertEqual((ship.goods, ship.escrow), original)
        a = s.settlements["A"]
        s.visited_settlements = s.discovered_settlements = ["A"]
        self.assertNotIn("Tess", str(town_accounts(s, a)))
        self.assertIn("another port", str(town_accounts(s, a)))
        s.discovered_npcs = s.introduced_npcs = [heir.uid]
        before = s.to_dict()
        self.assertIn("Tess", str(town_accounts(s, a)))
        self.assertEqual(s.to_dict(), before)
        e.process_caravans(240)
        self.assertEqual(heir.wealth, 400+ship.fees)
        ocean_trade.dispatch(e, 1440, {})
        e.process_caravans(1680)
        ship.condition = 48
        a.stocks[CORD] = 1
        a.stocks[WOOD] = 2
        before = money(s)
        ocean_trade.dispatch(e, 2880, {})
        self.assertEqual((ship.condition, a.stocks[CORD], a.stocks[WOOD], money(s)), (100, 0, 0, before))
        EstateLedger(s, e.history)._transfer(heir, [], 2890)
        self.assertEqual(ship.owner_uid, ship.home)

    def test_legacy_and_invalid_freight(self):
        sim = market(self.reg)
        legacy = sim.state.to_dict()
        self.assertNotIn("merchant_ships", legacy)
        self.assertEqual(LivingWorldState.from_dict(legacy).merchant_ships, {})
        ship = start(sim)
        for changes in (dict(goods={ORE: -1}), dict(escrow=0), dict(owner_uid="unknown"),
                        dict(required=0), dict(commission=0), dict(goods={ORE: 90}),
                        dict(held=1), dict(destination="")):
            raw = sim.state.to_dict()
            raw["merchant_ships"][ship.uid].update(changes)
            self.assertFalse(valid_fleet(raw))
            with self.assertRaisesRegex(ValueError, "merchant fleet"):
                LivingWorldState.from_dict(raw)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_native_pricing_and_steering_across_weather_and_budget_boundaries(self):
        sim = market(self.reg)
        offers, sailings = [], []
        for i in range(4096):
            offers.append((i*111 % 1000001, i*5 % 173, i % 49, i % 23, 1+i*7 % 41,
                           i*115 % 1000001, i*3 % 2341, i % 101))
            sailings.append((i % 361, i % 101, i*5 % 101, i % 11, i % 49, 48, (i//3) % 2))
        with terrain_worker(require_full=True) as client, markets_batches(sim, client, True) as stats:
            for mode, rows in ((EXPORT, offers), (SAIL, sailings)):
                self.assertEqual(sim.economy.regional_calculation(mode, rows), calculate(mode, rows))
        self.assertEqual((stats["export"], stats["sail"], stats["verified"]), (4096, 4096, 2))
        self.assertEqual(stats["fallback"] + stats["errors"], 0)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_native_closed_storm_and_return_replay(self):
        native, reference = market(self.reg), market(self.reg)
        with terrain_worker(require_full=True) as client, markets_batches(native, client, True) as stats:
            self.assertEqual(replay(native), replay(reference))
        self.assertGreater(stats["export"], 0)
        self.assertGreater(stats["sail"], 0)
        self.assertGreater(stats["freight"], 0)
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(stats["fallback"] + stats["errors"], 0)
