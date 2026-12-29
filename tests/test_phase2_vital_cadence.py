"""Player physiology follows game time across realtime, progress and offline advances."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import WaitCommand
from worldseed.systems.recovery import ThermalConditions


class VitalCadenceTests(unittest.TestCase):
    def fixture(self, start=480):
        sim, _ = prepared_engine(self)
        sim.clock.minute = sim.state.clock_minute = sim._last_player_wound_tick_minute = start
        sim.entities.get(sim.player_id, Inventory).items.clear()
        return sim, sim.entities.get(sim.player_id, Vitals)

    def advance(self, sim, minutes):
        sim.clock.minute += minutes
        sim._update_vitals(minutes)

    def test_wait_and_progress_frames_only_charge_hours_actually_at_risk(self):
        results = []
        for step in (480, 60, 7):
            sim, v = self.fixture()
            v.hunger, v.thirst, v.stamina = 85, 80, 0

            def progress(command, total, advance):
                for offset in range(0, total, step):
                    advance(min(step, total - offset))

            if step < 480:
                sim._action_progress_callback = progress
            with patch("worldseed.systems.recovery.thermal_conditions",
                       return_value=ThermalConditions(15, 0, False, 0)), patch.object(sim, "_ensure_nearby_world"):
                sim.execute(WaitCommand(sim.player_id, 480))
            events = [(row["minute"], row["source"], row["amount"]) for row in sim.state.player_combat_log]
            results.append((v, events))
        self.assertEqual(results[1:], results[:1] * 2)
        v, events = results[0]
        self.assertEqual((v.hp, v.hunger, v.thirst, v.stamina), (90, 100, 100, 100))
        self.assertEqual(events, [(780, "Starvation", 1),
                                  (840, "Starvation", 1), (840, "Dehydration", 2),
                                  (900, "Starvation", 1), (900, "Dehydration", 2),
                                  (960, "Starvation", 1), (960, "Dehydration", 2)])

    def test_three_days_without_supplies_matches_hourly_or_single_advance(self):
        with patch("worldseed.systems.recovery.thermal_conditions",
                   return_value=ThermalConditions(15, 0, False, 0)):
            for step in (60, 480, 1440, 4320):
                with self.subTest(step=step):
                    sim, v = self.fixture()
                    for _ in range(4320 // step):
                        self.advance(sim, step)
                    self.assertEqual((v.hp, v.hunger, v.thirst), (5, 100, 100))

    def test_first_day_cost_and_non_hourly_start(self):
        sim, v = self.fixture(491)
        with patch("worldseed.systems.recovery.thermal_conditions",
                   return_value=ThermalConditions(15, 0, False, 0)):
            for _ in range(1440):
                self.advance(sim, 1)
        self.assertEqual((v.hp, v.hunger, v.thirst), (100, 48, 60))

    def test_walking_recovers_faster_than_work_and_standing_faster_than_walking(self):
        sim, v = self.fixture()
        v.stamina = 10
        sim.set_free_movement_enabled(True)
        with patch.object(sim,"_ensure_nearby_world"):
            for _ in range(12):
                sim.update_free_movement(.016,1,0,True)
            paid = v.stamina
            self.assertLess(paid,10)
            self.assertTrue(sim.update_free_movement(.016,1,0))
            self.assertEqual(sim.advance_realtime(2),2)
            self.assertEqual(v.stamina,paid+10)
            sim.update_free_movement(.016,0,0)
            self.assertEqual(sim.advance_realtime(2),2)
            self.assertEqual(v.stamina,paid+26)

    def test_stamina_only_on_absolute_boundaries_and_no_dry_recovery_in_water(self):
        sim, v = self.fixture()
        v.stamina = 10
        sim.state.player_food_effects["stamina"] = 520
        for _ in range(50):
            sim._update_vitals(0)
        self.assertEqual(v.stamina, 10)
        self.advance(sim, 9)
        self.assertEqual(v.stamina, 19)
        for _ in range(31):
            self.advance(sim, 1)
        self.assertEqual(v.stamina, 51)  # Forty minutes plus one food bonus before expiry.
        with patch("worldseed.systems.swimming.exposure", return_value=SimpleNamespace(mode="swimming")):
            self.advance(sim, 10)
        self.assertEqual(v.stamina, 51 - 2 * max(1, 3 - sim.player_attribute("endurance") // 6))

    def test_tactical_recovery_follows_five_minute_boundaries(self):
        sim,v=self.fixture(481)
        sim.state.tactical_foe="npc:opponent"
        v.stamina=0
        self.advance(sim,3)
        self.assertEqual(v.stamina,0)
        self.advance(sim,1)
        self.assertEqual(v.stamina,1)
        self.advance(sim,10)
        self.assertEqual(v.stamina,3)

    def test_ten_minute_wetting_retains_hourly_thermal_damage_and_rewarming(self):
        sim, v = self.fixture()
        v.body_temp = 20
        base = -25 + sim.world.generator.sample_fields(sim.player_pos).temperature * 65 // 65535
        sampled = []

        def weather(minute, x, y):
            sampled.append(minute)
            return dict(temp_delta=(0 if minute == 540 else 15) - base)

        # Snowpack reads preceding hours independently of the wetting ticks.
        with patch("worldseed.systems.snowpack.underfoot",return_value=0), \
                patch.object(sim.environment.weather, "at", side_effect=weather):
            self.advance(sim, 189)
        self.assertEqual(sampled, list(range(490, 661, 10)))
        self.assertEqual((v.hp, v.body_temp), (99, 21))
        self.assertEqual(sim.state.player_combat_log[-1]["minute"], 540)

    def test_bonuses_expiring_before_midnight_count_only_while_active(self):
        for mode in ("live", "full"):
            sim, v = self.fixture(1260)
            v.stamina = 0
            sim.state.player_food_effects = dict(recovery=1381, stamina=1381, cold_resist=1381)
            sim.state.player_wounds = [dict(severity=50, bleeding=0)]
            base = -25 + sim.world.generator.sample_fields(sim.player_pos).temperature * 65 // 65535
            # Isolate bonus expiry at a fixed dry 2 C. Wet clothing now
            # adds an independent cooling penalty, tested in test_dev72_weather.
            with patch.object(sim.environment.weather, "at",
                              return_value=dict(temp_delta=2 - base, rain=0)):
                if mode == "live":
                    sim._advance_time(240)
                else:
                    sim.advance_offline(240, mode)
            self.assertFalse(sim.state.player_food_effects)
            self.assertEqual(sim.state.player_wounds[0]["severity"], 44)
            self.assertEqual((v.stamina, v.body_temp), (100, 48))

    def test_clotting_and_severe_bleeding_match_minute_steps_with_no_duplicate_tick(self):
        results = []
        for step in (1, 5, 120):
            sim, v = self.fixture()
            sim.state.player_wounds = [dict(severity=32, bleeding=9), dict(severity=70, bleeding=4)]
            for _ in range(120 // step):
                self.advance(sim, step)
            before = deepcopy((v, sim.state.player_wounds))
            sim._tick_player_wounds(v)
            self.assertEqual(before, (v, sim.state.player_wounds))
            results.append(before)
        self.assertEqual(results[1:], results[:1] * 2)
        self.assertEqual(results[0][0].blood, 32)
        self.assertEqual([w["bleeding"] for w in results[0][1]], [0, 0])

    def test_safe_offline_does_not_back_charge_wounds_on_the_next_action(self):
        sim, v = self.fixture()
        sim.state.player_wounds = [dict(severity=80, bleeding=8)]
        sim.advance_offline(480, "safe")
        sim._tick_player_wounds(v)
        self.assertEqual((v.hp, v.blood, v.stamina), (100, 100, 100))
        self.advance(sim, 1)
        self.assertEqual((v.hp, v.blood), (99, 98))

    def test_long_absence_stops_sampling_exposure_on_death(self):
        sim, v = self.fixture()
        with patch("worldseed.systems.recovery.thermal_conditions",
                   return_value=ThermalConditions(15, 0, False, 0)) as thermal:
            self.advance(sim, 100 * 120 * 1440)
        self.assertEqual(v.hp, 0)
        self.assertLess(thermal.call_count, 120)
