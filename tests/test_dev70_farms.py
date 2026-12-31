"""End-to-end garden commands and named farmers using the same crop plots."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_npc_production_economy as production
from tests.test_homestead_safety import prepared_engine
from worldseed.app import _farm_menu, UI_BACK
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.sim.commands import FertilizeCommand, HarvestCommand, IrrigateCommand, PlantCommand, TillCommand
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.state import CropPlot, LivingWorldState, SoilState, pos_key
from worldseed.ui.farming import plot_report, seed_rows


class PlayerGardenTests(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.sim._ensure_nearby_world = lambda *a, **kw: None
        self.pid = self.sim.player_id
        self.inv = self.sim.entities.get(self.pid, Inventory)
        pos = self.sim.player_pos
        self.key = pos_key(pos.x, pos.y, pos.z)
        self.plant = PlantCommand(self.pid, "core:wheat")

    def test_failure_preserves_seed_water_and_time(self):
        sim = self.sim
        self.inv.add("core:wheat_seed", 1)
        start = sim.clock.minute
        for cmd in (TillCommand(self.pid), self.plant, HarvestCommand(self.pid), IrrigateCommand(self.pid)):
            sim.execute(cmd)
        self.assertEqual(sim.clock.minute, start)
        self.inv.add("core:digging_stick", 1)
        self.sim.state.player_held_tool = "core:digging_stick"
        sim.execute(TillCommand(self.pid + 1))
        self.assertEqual(sim.clock.minute, start)
        sim.execute(TillCommand(self.pid))
        self.assertGreater(sim.clock.minute, start)
        sim.clock.minute = 90 * 1440 + 480
        sim.execute(self.plant)
        self.assertEqual(sim.clock.minute, 90 * 1440 + 480)
        self.assertNotIn(self.key, sim.state.crops)
        self.assertEqual(self.inv.count("core:wheat_seed"), 1)
        self.assertIn("Plant in spring", dict(seed_rows(sim))["core:wheat"])

    def test_till_sow_irrigate_feed_grow_harvest_and_rotate(self):
        sim = self.sim
        self.inv.add("core:digging_stick", 1)
        self.sim.state.player_held_tool = "core:digging_stick"
        self.inv.add("core:wheat_seed", 1)
        sim.execute(TillCommand(self.pid))
        self.assertEqual(seed_rows(sim)[0][0], "core:wheat")
        sim.execute(self.plant)
        plot, soil = sim.state.crops[self.key], sim.state.soils[self.key]
        self.assertEqual(self.inv.count("core:wheat_seed"), 0)
        before = sim.clock.minute
        for cmd in (self.plant, HarvestCommand(self.pid), IrrigateCommand(self.pid), FertilizeCommand(self.pid)):
            sim.execute(cmd)
        self.assertEqual(sim.clock.minute, before)
        self.inv.add("core:clean_water", 2)
        sim.execute(IrrigateCommand(self.pid))
        sim.execute(IrrigateCommand(self.pid))
        self.assertEqual(plot.moisture, 85)
        self.assertEqual(self.inv.count("core:clean_water"), 1)
        plot.moisture = 25
        sim.world.set_terrain(sim.player_pos.moved(1, 0), "core:lake_shallow")
        sim.execute(IrrigateCommand(self.pid))
        self.assertEqual(plot.moisture, 60)
        self.assertEqual(self.inv.count("core:clean_water"), 1)
        self.inv.add("core:bone_meal", 1)
        before = soil.phosphorus
        sim.execute(FertilizeCommand(self.pid))
        self.assertEqual(soil.phosphorus, min(100, before + 30))
        self.assertEqual(self.inv.count("core:bone_meal"), 0)
        # Ordinary hourly crop rules under controlled mild, rainy conditions.
        fields = sim.world.generator.sample_fields(sim.player_pos)
        delta = 55 - int(fields.temperature) * 100 // 65535
        for hour in range(1, 160):
            sim.clock.advance(60)
            weather = {"rain": 1 + int(hour % 3 == 0), "temp_delta": delta}
            with patch.object(sim.environment.weather, "at", return_value=weather):
                sim.environment.hourly_update(sim.clock.minute)
            if plot.mature:
                break
        self.assertIn("Ready to harvest", plot_report(sim))
        # This fixture advances the crop clock without simulating travel or
        # combat. Harvest in daylight so the separate nighttime encounter
        # system cannot pause the rotation between the two commands.
        sim.clock.advance((8*60 - sim.clock.minute % 1440) % 1440)
        sim.execute(HarvestCommand(self.pid))
        self.assertNotIn(self.key, sim.state.crops)
        self.assertEqual(soil.last_crop_id, "core:wheat")
        self.assertGreater(self.inv.count("core:wheat_seed"), 0)
        amount = self.inv.count("core:wheat")
        self.assertGreater(amount, 0)
        sim.execute(HarvestCommand(self.pid))
        self.assertEqual(self.inv.count("core:wheat"), amount)
        sim.execute(self.plant)
        self.assertGreater(sim.state.crops[self.key].disease, soil.disease_pressure)

    def test_farm_browser_retains_row_and_is_observational(self):
        keys = iter(["DOWN", "\r", "PGDN", "ESC", "END", "\r", "PGDN", "ESC", "ESC"])
        frames = []
        term = SimpleNamespace(size=lambda: (48, 16), read_key=lambda: next(keys), present=frames.append)
        before = deepcopy(self.sim.state.to_dict())
        ctx = SimpleNamespace(sim=self.sim, player_id=self.pid)
        with patch.object(self.sim.world, "tile_at", side_effect=AssertionError("unprepared read")):
            self.assertEqual(_farm_menu(ctx, term), UI_BACK)
        self.assertEqual(before, self.sim.state.to_dict())
        self.assertIn("PLANT A SEED", frames[2])
        self.assertEqual(frames[1], frames[4])
        self.assertIn("INSPECT PLOT", frames[6])
        for frame in frames:
            self.assertLessEqual(len(frame.splitlines()), 16)
            self.assertLessEqual(max(map(len, frame.splitlines())), 48)


class NamedFarmerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        production.NPCProductionEconomyTests.setUpClass()

    def setUp(self):
        self.f = production.NPCProductionEconomyTests().fixture("farmer", "core:field_wheat")
        self.proc = self.f.professions.registry.settlement_processes["core:field_wheat"]

    def priority(self, minute=540):
        f = self.f
        return f.professions.farm_work_priority(f.npc, f.town, self.proc, minute=minute)

    def test_hourly_and_offline_growth_match_farmland_warmth_and_preserve_legacy(self):
        f = self.f
        fields = SimpleNamespace(temperature=32768)
        generator = SimpleNamespace(version=8, sample_fields=lambda _: fields)
        env = EnvironmentSystem(f.state, f.professions.registry, b"crop", None,
                                world=SimpleNamespace(generator=generator))
        with patch.object(env.weather, "at", return_value={"rain": 0, "temp_delta": -3}):
            for temperature in (32768, 5500, 62000):
                fields.temperature = temperature
                for coarse in (False, True):
                    with self.subTest(temperature=temperature, coarse=coarse):
                        f.state.crops["8,8,0"] = plot = CropPlot("core:beans", 8, 8, 0, 0, health=80)
                        if coarse:
                            env.coarse_advance(0, 240)
                        else:
                            env.hourly_update(60)
                        if temperature == 32768:
                            self.assertGreater(plot.health, 80)
                        else:
                            self.assertLess(plot.health, 80)
        generator.version = 7
        self.assertEqual(env._crop_temperature(72, -5, -3),
                         hash_u64(b"crop", "temp", 1, -1) % 60 + 15 - 3)

    def test_one_withdrawal_four_timed_plots_before_surplus_sale(self):
        f = self.f
        f.home.items = {"core:wheat_seed": 4, "core:turnip": 8}
        planted = []
        for minute in range(540, 690):
            f.ai.tick_update(minute, WorldPos(0, 0, 0))
            if len(f.state.crops) > len(planted):
                planted.append(minute)
                self.assertEqual(f.home.items["core:turnip"], 8)
            if f.town.stocks.get("core:turnip"):
                break
        self.assertEqual(len(planted), 4)
        self.assertTrue(all(b - a >= 12 for a, b in zip(planted, planted[1:])))
        transfers = [t for t in f.state.physical_goods_transfers.values() if "core:wheat_seed" in t.items]
        self.assertEqual([t.items["core:wheat_seed"] for t in transfers], [4])
        self.assertFalse(f.npc.inventory.get("core:wheat_seed"))
        self.assertGreater(f.town.stocks.get("core:turnip", 0), 0)

    def test_sowing_starts_at_field_gate_while_market_keeps_its_normal_reach(self):
        f = self.f
        f.town.stocks = {"core:wheat_seed": 1}
        f.physical._skeleton.pieces.append(SimpleNamespace(
            role="field_gate", piece_id="core:field_gate", x=10, y=9))
        tasks = f.professions.plan_work(f.npc, f.town, 540)
        market, field = [t for t in tasks if t["kind"] == "move"]
        self.assertFalse(market.get("exact"))
        self.assertTrue(field["exact"])
        self.assertEqual((field["x"], field["y"]), (9, 9))
        self.assertEqual(f.town.stocks, {"core:wheat_seed": 1})

    def test_priority_requires_seed_access_season_and_a_compatible_plot(self):
        f = self.f
        self.assertEqual(self.priority(), 0)
        f.town.stocks = {"core:wheat_seed": 2}
        before = deepcopy(f.state.to_dict())
        self.assertEqual(self.priority(), 1)
        self.assertEqual(self.priority(90 * 1440), 0)
        self.assertEqual(f.state.to_dict(), before)
        f.npc.wealth = 0
        self.assertEqual(self.priority(), 0)
        f.home.items = {"core:wheat_seed": 1}
        f.home.property_id = "other"
        self.assertEqual(self.priority(), 0)
        f.state.crops["8,8,0"] = plot = CropPlot("core:wheat", 8, 8, 0, 0, moisture=25)
        self.assertEqual(self.priority(), 2)
        plot.mature = True
        self.assertEqual(self.priority(), 3)
        f.physical._skeleton.parcels[0].crop_id = "core:turnip"
        self.assertEqual(self.priority(), 0)

    def test_working_round_takes_time_clears_early_pests_and_has_a_cooldown(self):
        f = self.f
        f.professions.world = SimpleNamespace(settlement_plan_version=19)
        plot = f.state.crops["8,8,0"] = CropPlot("core:wheat", 8, 8, 0, 0, weeds=9, vermin=1)
        tasks = f.professions.plan_work(f.npc, f.town, 540)
        task = next(t for t in tasks if t.get("on_complete") == "profession_farm")
        self.assertEqual(task["farm_action"], "inspect")
        f.npc.x = f.npc.y = 8
        uid = task["reservation_uid"]
        self.assertEqual(f.activities.progress(uid, f.npc.uid, 545), "active")
        self.assertEqual((plot.weeds, plot.vermin), (9, 1))
        self.assertEqual(f.activities.progress(uid, f.npc.uid, 580), "completed")
        self.assertTrue(f.professions.complete_activity(f.npc, f.town, task, 580))
        self.assertEqual((plot.weeds, plot.vermin), (4, 0))
        self.assertEqual(self.priority(590), 0)
        self.assertEqual(self.priority(760), 1)

    def test_farmer_protects_player_sowing_and_respects_job_given_mid_trip(self):
        f = self.f
        plot = f.state.crops["8,8,0"] = CropPlot("core:wheat", 8, 8, 0, 0, mature=True, player_sown=True)
        self.assertEqual(self.priority(), 0)
        plot.player_sown = False
        tasks = f.professions.plan_work(f.npc, f.town, 540)
        task = next(t for t in tasks if t.get("on_complete") == "profession_farm")
        plot.harvest_until, plot.harvest_issuer = 600, f.npc.uid
        self.assertEqual(self.priority(545), 0)
        f.npc.x = f.npc.y = 8
        uid = task["reservation_uid"]
        f.activities.progress(uid, f.npc.uid, 545)
        self.assertEqual(f.activities.progress(uid, f.npc.uid, 570), "completed")
        self.assertFalse(f.professions.complete_activity(f.npc, f.town, task, 570))
        self.assertEqual(self.priority(600), 3)

    def test_ripe_harvest_overflow_and_rotation_survive_reload_only_once(self):
        f = self.f
        key = "8,8,0"
        f.state.crops[key] = CropPlot("core:wheat", 8, 8, 0, 0, mature=True)
        f.state.soils[key] = SoilState(8, 8, 0)
        tasks = f.professions.plan_work(f.npc, f.town, 540)
        task = next(t for t in tasks if t.get("on_complete") == "profession_farm")
        old_task = deepcopy(task)
        f.npc.x = f.npc.y = 8
        uid = task["reservation_uid"]
        self.assertEqual(f.activities.progress(uid, f.npc.uid, 545), "active")
        self.assertEqual(f.activities.progress(uid, f.npc.uid, 570), "completed")
        with patch.object(f.goods, "carry_capacity", return_value=(0, 0)):
            self.assertTrue(f.professions.complete_activity(f.npc, f.town, task, 570))
        self.assertFalse(f.professions.complete_activity(f.npc, f.town, old_task, 575))
        state = LivingWorldState.from_dict(f.state.to_dict())
        self.assertNotIn(key, state.crops)
        self.assertEqual(state.soils[key].last_crop_id, "core:wheat")
        self.assertFalse(state.npcs[f.npc.uid].inventory)
        self.assertGreater(state.ground_piles[key].items["core:wheat"], 0)
        self.assertGreater(state.ground_piles[key].items["core:wheat_seed"], 0)
