"""One cargo travels by a prepared ferry, then changes hands at a real berth."""
from types import SimpleNamespace as Box
from unittest import TestCase, skipUnless
from unittest.mock import patch
import sys

from tests.test_blood_markets import fixture, ORE
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.sim.commands import HarborTradeCommand
from worldseed.systems import harbor
from worldseed.systems.regional_markets import calculate, FREIGHT
from worldseed.systems.state import LivingWorldState
from worldseed.ui import harbor_trade


def wharf(reg):
    sim = fixture(reg)
    sim.registry, sim.player_id, sim.player_pos = reg, 1, WorldPos(0, 0, 0)
    sim.clock = Box(minute=720)
    sim.interiors = Box(player_presence=lambda: None)
    sim.state.discovered_settlements = {"C"}
    sim.inv = Inventory({harbor.COIN: 500, ORE: 8})
    sim.entities = Box(get=lambda *_: sim.inv)
    sim.water = Box(current=20, depth="shallow")
    sim.weather = {"storm_intensity": 0}
    sim.property_security = Box(blocks_player=lambda _: False)
    sim.environment = Box(fluid_passable=lambda _: True, weather=Box(at=lambda *_: sim.weather))
    sim.fishing = Box(prepared_region_at=lambda _: sim.water)
    sim.is_discovered = lambda _: True
    sim.homestead = Box(at=lambda _: None)
    sim.resources = Box(prepared_feature_at=lambda _: None)
    sim.parts = {i: Box(owner="player", condition=100, structure_id=s)
                 for i, s in enumerate((harbor.SHIP, "core:port_deck"))}
    sim.building = Box(structure_at=lambda p: sim.parts.get(p.x) if not p.y else None,
                       passable=lambda p: True)
    sim.world = Box(prepared_tile_at=lambda p: None if p.y or p.x not in range(5)
                    else Box(terrain=Box(passable=p.x >= 2, tags=() if p.x >= 2 else ("water",))))
    sim.settlement_physicalization = Box(passable=lambda p: True, cell_at=lambda p:
        Box(road_ids=("roadA",), settlement_id="C") if p.x == 4 else None)
    sim.state.trade_routes.pop("BC")
    sim.state.trade_routes["AC"].danger = 0
    sim.economy.route_planner = Box(version=3, record_usage=lambda *_: None, plan_by_uid=lambda _:
        Box(crossings=[dict(uid="quay", kind="ferry", river_class=4)]))
    return sim


def command(sim, item=ORE, qty=2, buy=False):
    return HarborTradeCommand(1, "C", item, qty, buy, sim.economy.trade_price("C", item, buy))


class HarborTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def test_no_remote_sale_stale_price_or_invented_road(self):
        sim = wharf(self.reg)
        before = sim.state.to_dict()
        self.assertTrue(harbor.berth(sim)[0])
        self.assertEqual(harbor.trade(sim, command(sim, qty=9))[0], 0)
        self.assertEqual(harbor.trade(sim, HarborTradeCommand(1, "C", ORE, 2, False, -1))[0], 0)
        sim.weather["storm_intensity"] = 55
        self.assertFalse(harbor.berth(sim)[0])
        sim.weather.clear()
        sim.environment.fluid_passable = lambda q: q.x != 3
        self.assertFalse(harbor.berth(sim)[0])
        sim.environment.fluid_passable = lambda _: True
        sim.property_security.blocks_player = lambda q: q.x == 3
        self.assertFalse(harbor.berth(sim)[0])
        sim.property_security.blocks_player = lambda _: False
        sim.parts[1].structure_id = "core:port_net"
        self.assertTrue(harbor.berth(sim)[0])
        sim.settlement_physicalization.passable = lambda q: q.x != 3
        self.assertFalse(harbor.berth(sim)[0])
        sim.parts[1].condition = 0
        sim.settlement_physicalization.passable = lambda _: True
        self.assertFalse(harbor.berth(sim)[0])
        self.assertEqual(sim.inv.count(ORE), 8)
        self.assertEqual(sim.state.to_dict(), before)

    def test_mixed_charter_lighter_shuttles_include_only_its_private_lots(self):
        from worldseed.systems.water_freight import passage_delay
        sim = wharf(self.reg)
        state, economy = sim.state, sim.economy
        route = state.trade_routes["AC"]
        # 20 available slots. Six units of ore use 18. Two private coal
        # loads add 4 more slots, requiring a second trip.
        self.assertEqual(passage_delay(economy, route, {ORE: 6}, 0, "ship"), 12)
        for uid in ("other","ship"):
            state.freight_orders[uid] = Box(item_id="core:coal", quantity=2, train_uid=uid)
        self.assertEqual(passage_delay(economy, route, {ORE: 6}, 0, "ship"), 20)
        self.assertEqual(state.freight_orders["ship"].quantity, 2)

    def test_pier_can_wrap_around_the_hull_and_sell_copper(self):
        sim = wharf(self.reg)
        sim.world.prepared_tile_at = lambda p: (Box(terrain=Box(passable=True,
            tags=("water",) if p.y == 0 else ())) if p.x in (0,1) and p.y in (0,1) else None)
        sim.settlement_physicalization.cell_at = lambda p: (
            Box(road_ids=("landing",), settlement_id="C") if p == WorldPos(0,1,0) else None)
        dock, error = harbor.berth(sim)
        self.assertFalse(error)
        dock.town.stocks["core:copper_ore"] = 45
        self.assertIn("core:copper_ore", harbor.offers(sim,dock)[True])

    def test_closed_ferry_and_detour(self):
        sim = wharf(self.reg)
        road = sim.state.route_infrastructure["roadA"]
        road.temporary_crossing_closures["quay"] = 90
        sim.economy._create_caravans(0)
        self.assertFalse(sim.state.caravans)
        road.detour_regions = ["0,0"]
        sim.economy._create_caravans(1)
        trip, = sim.state.caravans.values()
        self.assertEqual(trip.arrive_minute, 721)

    def test_escape_from_quantity_retains_counter(self):
        sim = wharf(self.reg)
        ctx = Box(sim=sim, player_id=1)
        before = sim.state.to_dict()
        with patch.object(harbor_trade, "browse_counter", side_effect=["sell", ORE, None]) as browse, \
                patch.object(harbor_trade, "choose_quantity", return_value=None):
            self.assertEqual(harbor_trade.open_harbor(ctx, None, "back"), "back")
            self.assertIs(browse.call_args_list[1].args[2], browse.call_args_list[2].args[2])
        self.assertEqual(sim.state.to_dict(), before)

    def trip(self, sim):
        state, economy = sim.state, sim.economy
        a, b = state.settlements["A"], state.settlements["C"]
        copper = a.wealth+b.wealth+sim.inv.count(harbor.COIN)
        economy._create_caravans(0)
        trip, = state.caravans.values()
        self.assertGreater(trip.arrive_minute, 720)
        self.assertEqual(trip.goods[ORE]+a.stocks[ORE], 140)
        economy.process_caravans(trip.arrive_minute)
        self.assertEqual(b.stocks[ORE]+a.stocks[ORE], 140)
        self.assertGreater(harbor.trade(sim, command(sim))[0], 0)
        self.assertEqual(sim.inv.count(ORE)+a.stocks[ORE]+b.stocks[ORE], 148)
        b.stocks["core:coal"] = 1
        bloom = "core:iron_bloom"
        b.stocks[bloom] = economy.targets[bloom]
        before = b.stocks[ORE]
        proc = self.reg.settlement_processes["core:iron_smelt"]
        self.assertEqual(economy._run_process(b, proc, proc.workers), 1)
        self.assertEqual(b.stocks[ORE], before-2)
        self.assertEqual(b.stocks["core:coal"], 0)
        self.assertGreater(harbor.trade(sim, command(sim, bloom, 1, True))[0], 0)
        self.assertEqual(sim.inv.count(bloom), 1)
        self.assertEqual(a.wealth+b.wealth+sim.inv.count(harbor.COIN), copper)
        self.assertEqual(b.stocks[bloom], economy.targets[bloom])
        self.assertEqual(LivingWorldState.from_dict(state.to_dict()).to_dict(), state.to_dict())
        return state.to_dict(), sim.inv.items

    def test_freight_settlement_and_smelting(self):
        self.trip(wharf(self.reg))

    @skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_native_round_trip_and_water_limits(self):
        sim = wharf(self.reg)
        rows = [(50, 60, bulk, depth, hull, storm, legs) for bulk in (1, 2, 5, 90)
                for depth in range(6) for hull in (0, 1, 20, 90, 100)
                for storm in (0, 30, 54, 55, 100) for legs in (1, 3)]
        reference = self.trip(wharf(self.reg))
        with terrain_worker(require_full=True) as client, markets_batches(sim, client, True) as stats:
            self.assertEqual(sim.economy.regional_calculation(FREIGHT, rows), calculate(FREIGHT, rows))
            self.assertEqual(self.trip(sim), reference)
        self.assertGreater(stats["freight"], len(rows))
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(stats["errors"] + stats["fallback"], 0)
