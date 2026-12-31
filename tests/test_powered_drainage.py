"""End to end operation, finite water and the optional Blood lift kernel."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tests import test_phase4_miners as miners
from tests import test_rc5_gameplay as gameplay
from tests.test_ui_rc2 import _fake_term
from tools.blood_terrain.nature import nature_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.app import _action_palette
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import MinePumpCommand
from worldseed.systems import mine_pumps as pumps, stolen_goods
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.state import CropPlot, FluidCell, IrrigationChannel, LivingWorldState, MinePump
from worldseed.ui.navigation import ACTION_WORK
from worldseed.ui.pump_controls import choose_pump
from worldseed.ui.session import NavigationStack, RouteState


class PumpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def fixture(self):
        state = LivingWorldState()
        world = miners.FakeWorld(self.registry)
        env = EnvironmentSystem(state, self.registry, b"pump", None, world)
        state.mine_pumps["5,5,0"] = MinePump(5, 5, 0, True)
        state.channels["5,4,0"] = IrrigationChannel(5, 4, 100)
        state.fluids["5,5,-2"] = FluidCell(5, 5, -2, "water", 250)
        return SimpleNamespace(state=state, world=world, environment=env,
                               player_pos=WorldPos(5, 5), interiors=SimpleNamespace(player_presence=lambda: None))

    def test_player_builds_refuels_redirects_repairs_and_salvages(self):
        td, db, _, world, entities, player, sim = gameplay.RC5GameplayTests().make_sim(
            seed=b"engine-house", items=dict(pumps.PARTS), gen_version=4)
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        inv = entities.get(player, Inventory)
        p = sim.player_pos
        world.set_terrain(p, "core:cave_mouth")
        world.set_terrain(p.moved(0, 0, -1), "core:shaft")
        for dx, dy in pumps.SIDES:
            world.set_terrain(p.moved(dx, dy), "core:grass")
        sim.state.channels["0,-1,0"] = IrrigationChannel(0, -1, 5)
        cmd = MinePumpCommand(player, p.x, p.y, "install", 0, True)

        with patch.object(sim.resources, "blocks_movement", return_value=False):
            with patch("worldseed.systems.land_titles.player_work_allowed", return_value=False):
                self.assertEqual(0, pumps.operate(sim, cmd)[0])
            for bad in (MinePumpCommand(9, 0, 0, "install", 0, True),
                        MinePumpCommand(player, 1, 0, "install", 0, True),
                        MinePumpCommand(player, 0, 0, "install", 0, False)):
                self.assertEqual(0, pumps.operate(sim, bad)[0])
            inv.remove("core:coal", 1)
            self.assertEqual(0, pumps.operate(sim, cmd)[0])
            self.assertEqual(4, inv.count("core:wood"))
            self.assertFalse(sim.state.mine_pumps)
            inv.add("core:coal", 1)
            stolen_goods.mark(sim.state, "core:iron_bloom", 1, owner="smith")
            self.assertEqual(0, pumps.operate(sim, cmd)[0])
            self.assertEqual(1, stolen_goods.count(sim.state, "core:iron_bloom"))
            stolen_goods.take(sim.state, "core:iron_bloom", 1)
            start = sim.clock.minute
            sim.execute(cmd)
            self.assertIn("0,0,0", sim.state.mine_pumps, sim.log)
            pump = sim.state.mine_pumps["0,0,0"]
            self.assertEqual(start + 45, sim.clock.minute)
            self.assertTrue(all(not inv.count(item) for item in pumps.PARTS))
            self.assertEqual(0, pumps.operate(sim, cmd)[0])
            sim.execute(MinePumpCommand(player, 0, 0, "switch"))
            self.assertFalse(pump.enabled)
            inv.add("core:coal", 1)
            sim.execute(MinePumpCommand(player, 0, 0, "refuel"))
            self.assertEqual(720, pump.fuel)
            self.assertEqual(0, inv.count("core:coal"))
            sim.execute(MinePumpCommand(player, 0, 0, "redirect", 1))
            self.assertEqual((1, False), (pump.direction, pump.channel))
            pump.condition = 0
            for item, count in pumps.SERVICE.items():
                inv.add(item, count)
            sim.execute(MinePumpCommand(player, 0, 0, "service"))
            self.assertEqual(100, pump.condition)
            self.assertTrue(all(not inv.count(item) for item in pumps.SERVICE))
            db.save_state(turn=sim.clock.minute, tile_deltas=world.dirty_tiles, player_id=player,
                          position=p, inventory=dict(inv.items), sim_state=sim.state.to_dict())
            self.assertEqual([], db.verify())
            restored = LivingWorldState.from_dict(db.load_sim_state())
            self.assertEqual(sim.state.mine_pumps, restored.mine_pumps)
            sim.execute(MinePumpCommand(player, 0, 0, "remove"))
            self.assertFalse(sim.state.mine_pumps)
            self.assertEqual((2, 1), (inv.count("core:wood"), inv.count("core:iron_bloom")))

    def test_lift_reopens_reserved_miner_trip_and_waters_crop(self):
        state, town, npc, world, _, _, _, mining = miners.Phase4MinerProfessionTests.fixture(self)
        env = EnvironmentSystem(state, self.registry, b"mine", None, world)
        step = mining.plan_work(npc, town, 100)[1]
        npc.x = npc.y = 5
        env.add_water(WorldPos(5, 5, -2), 250)
        state.mine_pumps["5,5,0"] = MinePump(5, 5, 0, True)
        channel = state.channels["5,4,0"] = IrrigationChannel(5, 4, 100)
        plot = state.crops["5,3,0"] = CropPlot("core:wheat", 5, 3, 0, 0, moisture=25)
        self.assertEqual("active", mining.transition(npc, step, 120))
        self.assertNotIn("started_minute", step)
        pumps.advance(env)
        self.assertEqual(190, state.fluids["5,5,-2"].amount)
        self.assertEqual("active", mining.transition(npc, step, 180))
        self.assertEqual("completed", mining.transition(npc, step, 195))
        self.assertEqual(-3, npc.z)
        with patch.object(env.weather, "at", return_value={"rain": 0}):
            env._water_fields(180)
        self.assertEqual((52, 32), (channel.water, plot.moisture))

    def test_dry_rigs_never_probe_distant_terrain(self):
        sim = self.fixture()
        sim.state.fluids.clear()
        sim.environment.add_water(WorldPos(-100, -100, -1), 240)
        with patch.object(sim.world, "tile_at", side_effect=AssertionError("unexpected terrain read")):
            pumps.advance(sim.environment)
        self.assertEqual(360, sim.state.mine_pumps["5,5,0"].fuel)

    def test_last_wear_fuel_and_channel_space_limit_water_exactly(self):
        sim = self.fixture()
        pump = sim.state.mine_pumps["5,5,0"]
        channel = sim.state.channels["5,4,0"]
        channel.water = 85
        pumps.advance(sim.environment)
        self.assertEqual((100, 235, 330, 99), (channel.water, sim.state.fluids["5,5,-2"].amount,
                                                pump.fuel, pump.condition))
        pumps.advance(sim.environment)
        self.assertEqual((0, 15, 330, 99), (pump.last_lift, pump.lifted, pump.fuel, pump.condition))
        channel.water, pump.fuel = 0, 33
        pumps.advance(sim.environment)
        self.assertEqual((16, 1), (channel.water, pump.fuel))
        pump.fuel, pump.condition = 720, 1
        pumps.advance(sim.environment, 99)
        self.assertEqual((76, 600, 0), (channel.water, pump.fuel, pump.condition))
        pumps.advance(sim.environment)
        self.assertEqual((76, 600, 0), (channel.water, pump.fuel, pump.condition))

    def test_stop_on_broken_ladder_blocked_outlet_or_incompatible_water(self):
        for case in ("blocked", "broken", "saline", "filled", "dirty", "paused", "no_fuel", "wall"):
            with self.subTest(case):
                sim = self.fixture()
                state = sim.state
                pump = state.mine_pumps["5,5,0"]
                if case == "blocked":
                    sim.world.set_terrain(WorldPos(5, 4), "core:cave_wall")
                elif case == "broken":
                    sim.world.set_terrain(WorldPos(5, 5, -1), "core:cave_floor")
                elif case == "saline":
                    state.fluids["5,5,-2"].fluid = "brine"
                elif case == "filled":
                    state.channels.clear()
                elif case == "dirty":
                    state.fluids["5,5,-2"].contamination = 1
                elif case == "paused":
                    pump.enabled = False
                elif case == "no_fuel":
                    pump.fuel = 0
                elif case == "wall":
                    sim.world.set_terrain(WorldPos(5, 5, -2), "core:cave_wall")
                before = state.to_dict()
                pumps.advance(sim.environment)
                self.assertEqual(before, state.to_dict())

    def test_fixed_outlet_and_shared_intake_are_not_double_spent(self):
        sim = self.fixture()
        state = sim.state
        state.channels.clear()
        first = state.mine_pumps["5,5,0"]
        first.channel = False
        second = MinePump(5, 3, 2, False)
        state.mine_pumps["5,3,0"] = second
        sim.world.set_terrain(WorldPos(5, 3), "core:cave_mouth")
        sim.world.set_terrain(WorldPos(5, 3, -1), "core:shaft")
        state.fluids.clear()
        state.fluids["5,4,-1"] = FluidCell(5, 4, -1, "water", 143)
        pumps.advance(sim.environment)
        self.assertEqual((0, 120), (first.lifted, second.lifted))
        state.fluids["5,5,-1"] = FluidCell(5, 5, -1, "water", 255)
        pumps.advance(sim.environment)
        self.assertEqual((37, 143), (first.lifted, second.lifted))
        self.assertEqual(180, state.fluids["5,4,0"].amount)
        self.assertEqual(398, sum(cell.amount for cell in state.fluids.values()))

    def test_hourly_before_irrigation_and_bounded_offline_work(self):
        sim = self.fixture()
        env = sim.environment
        with patch.object(env.weather, "at", return_value={"rain": 0}):
            env.hourly_update(60)
            self.assertEqual(59, sim.state.channels["5,4,0"].water)
            self.assertEqual(60, sim.state.mine_pumps["5,5,0"].lifted)
            with patch.object(pumps, "advance", wraps=pumps.advance) as service:
                env.coarse_advance(60, 365 * 1440)
                self.assertEqual(25, service.call_count)
        self.assertLessEqual(sim.state.channels["5,4,0"].water, 100)

    def test_validator_and_legacy_save(self):
        raw = self.fixture().state.to_dict()
        self.assertFalse(validate_sim_state(raw))
        for key, value in (("direction", 4), ("fuel", 2881), ("condition", -1), ("enabled", 1),
                           ("x", 6), ("channel", "yes"), ("last_lift", 10), ("fuel", True)):
            with self.subTest(key):
                row = raw["mine_pumps"]["5,5,0"]
                with patch.dict(row, {key: value}):
                    self.assertIn("invalid mine pump: 5,5,0", validate_sim_state(raw))
                    with self.assertRaises(ValueError):
                        LivingWorldState.from_dict(raw)
        raw["mine_pumps"] = {f"{x},0,0": dict(x=x, y=0, direction=1, channel=False)
                             for x in range(pumps.MAX_PUMPS + 1)}
        self.assertIn("invalid mine pump table", validate_sim_state(raw))
        del raw["mine_pumps"]
        self.assertFalse(LivingWorldState.from_dict(raw).mine_pumps)

    def test_action_hub_escape_restores_work_and_submit_dispatches(self):
        sim = self.fixture()
        ctx = SimpleNamespace(sim=sim, player_id=1)
        before = sim.state.to_dict()
        nav = NavigationStack(RouteState("work", "Work", selected=4, scroll=2))
        term = _fake_term(["END", "\r", "ESC", "ESC"], size=(48, 14))
        self.assertIsNone(choose_pump(ctx, term, nav))
        self.assertEqual((1, 4, 2), (nav.depth, nav.current.selected, nav.current.scroll))
        self.assertEqual(before, sim.state.to_dict())
        self.assertTrue(all(len(line) <= 48 for frame in term.frames for line in frame.splitlines()))
        sim.execute, sim.log = Mock(), []
        index = [k for k, _ in ACTION_WORK].index("mine_pump")
        _action_palette(ctx, _fake_term(["3"] + ["DOWN"] * index + ["\r", "1"]))
        sim.execute.assert_called_once_with(MinePumpCommand(1, 5, 5, "switch"))
        sim.execute.reset_mock()
        sim.state.mine_pumps.clear()
        _action_palette(ctx, _fake_term(["3"] + ["DOWN"] * index + ["\r", "1"]))
        sim.execute.assert_called_once_with(MinePumpCommand(1, 5, 5, "install", 0, True))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
    def test_blood_exact_rows_and_state(self):
        a, b = self.fixture(), self.fixture()
        for sim in (a, b):
            sim.state.crops["5,3,0"] = CropPlot("core:wheat", 5, 3, 0, 0, moisture=25)
        with terrain_worker() as client, nature_batches(b, client, verify=True) as stats:
            for phase in range(64):
                rows = [((i * 7 + phase * 13) % 256, 1 + (phase + i) % 6, (i * 13 + phase) % 256,
                         (phase * 123 + i * 11) % 2881, (phase + i) % 101,
                         i - 1 if i % 3 else -1, 1 + (phase * 7 + i) % 100) for i in range(64)]
                self.assertEqual(pumps.lifts(rows), b.environment._pump_lifts(rows))
            for hour in range(1, 13):
                for sim in (a, b):
                    sim.environment.hourly_update(60 * hour)
                self.assertEqual(a.state.to_dict(), b.state.to_dict())
            for sim in (a, b):
                sim.state.mine_pumps["5,5,0"].fuel = pumps.HOPPER
                sim.state.channels["5,4,0"].water = 0
                sim.environment.add_water(WorldPos(5, 5, -1), 254)
                sim.environment.coarse_advance(720, 1440 * 30)
            self.assertEqual(a.state.to_dict(), b.state.to_dict())
            self.assertGreaterEqual(stats["drainage"], 66)
            for name in ("channels", "fluids", "crops"):
                self.assertGreater(stats[name], 0)
            self.assertEqual(stats["verified"], stats["batches"])
            self.assertEqual(0, stats["fallback"] + stats["errors"])
