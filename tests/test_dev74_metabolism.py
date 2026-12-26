"""The game clock, accepted servings and physical work drive nutrition."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from tests.test_meal_ui import Keys
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import DrinkCommand, EatCommand, EatMealCommand
from worldseed.systems import metabolism
from worldseed.systems.disease import EpidemiologySystem
from worldseed.systems.food import NutritionSystem, reset_player_diet
from worldseed.systems.recovery import ThermalConditions, rest_conditions
from worldseed.systems.state import LivingWorldState
from worldseed.ui.meal_menu import choose_food
from worldseed.ui.screens import health_screen


class NutritionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_eating_absorbs_exact_remainders_and_never_repeats_the_transaction(self):
        state = LivingWorldState()
        body = state.player_metabolism
        vitals = Vitals(hunger=90)
        item = self.registry.items["core:beans"]
        NutritionSystem(state, self.registry).consume_item(item.id, vitals, 100)
        self.assertEqual(body["digest_calories"], item.calories)
        self.assertEqual(body["energy"], 1900)
        self.assertEqual(vitals.hunger, 90 - item.nutrition)
        metabolism.digest(body)
        self.assertGreater(body["digest_calories"], 0)
        self.assertEqual(body["energy"] + body["digest_calories"], 1900 + item.calories)
        restored = LivingWorldState.from_dict(state.to_dict())
        for _ in range(25):
            metabolism.digest(restored.player_metabolism)
        after = restored.player_metabolism
        self.assertEqual((after["stomach_ml"], after["energy"]), (0, 1900 + item.calories))
        for macro in ("protein", "carbs", "fat"):
            self.assertEqual(after[macro], metabolism.initial()[macro] + getattr(item, macro))
        self.assertEqual(len(restored.player_diet_history), 1)
        self.assertGreater(body["stomach_ml"], 0)

    def test_legacy_reset_and_save_verifier(self):
        raw = LivingWorldState().to_dict()
        del raw["player_metabolism"]
        self.assertFalse(validate_sim_state(raw))
        state = LivingWorldState.from_dict(raw)
        self.assertEqual(state.player_metabolism, metabolism.initial())
        state.player_metabolism["protein"] = 0
        reset_player_diet(state)
        self.assertEqual(state.player_metabolism, metabolism.initial())
        for key, value in (("digest_calories", 500), ("electrolytes", 101), ("stomach_ml", -1),
                           ("energy", False), ("fat_g", 0), ("lean_g", 90000)):
            raw["player_metabolism"] = dict(metabolism.initial(), **{key: value})
            self.assertIn("invalid player metabolism", validate_sim_state(raw), key)

    def test_work_and_heat_cost_water_and_salts_cold_costs_energy(self):
        idle, hot, cold = (LivingWorldState() for _ in range(3))
        a, b, c = Vitals(), Vitals(), Vitals()
        metabolism.exert(hot, 100)
        for state, vitals, drift in ((idle, a, 0), (hot, b, 2), (cold, c, -2)):
            metabolism.spend_hour(state.player_metabolism, vitals, 60, drift)
        self.assertGreater(b.thirst, a.thirst)
        self.assertLess(hot.player_metabolism["electrolytes"], idle.player_metabolism["electrolytes"])
        self.assertLess(cold.player_metabolism["energy"], idle.player_metabolism["energy"])
        self.assertEqual(hot.player_metabolism["effort"], 0)
        self.assertEqual(hot.player_metabolism["last_burn"], 172)

    def test_sustained_deficit_and_refeeding_change_body_composition(self):
        body = metabolism.initial()
        v = Vitals()
        for hour in range(1, 50):
            metabolism.spend_hour(body, v, hour * 60, 0)
        self.assertLess(body["lean_g"], 55000)
        self.assertLess(body["fat_g"], 13000)
        lean, fat = body["lean_g"], body["fat_g"]
        for _ in range(6):
            metabolism.ingest(body, 28, 0, 950, 18, 175, 6, 10, {"grain": 14})
            for _ in range(6):
                metabolism.digest(body)
        self.assertGreater(body["fat_g"], fat)
        metabolism.spend_hour(body, v, 50 * 60, 0)
        self.assertGreater(body["lean_g"], lean)
        self.assertTrue(metabolism.valid(body))

    def test_contamination_requires_unsafe_food_and_matching_pathogen(self):
        state = LivingWorldState()
        disease = EpidemiologySystem(state, self.registry, b"nutrition", None)
        with patch("worldseed.systems.disease.hash_u64", return_value=9):
            self.assertIsNone(disease.food_exposure("core:raw_game_meat", 600, 1))
            state.player_metabolism.update(vitamins=0, minerals=0)
            self.assertIsNone(disease.food_exposure("core:cooked_meat", 600, 1))
            uid = disease.food_exposure("core:raw_game_meat", 600, 1)
            self.assertEqual(disease.food_exposure("core:raw_game_meat", 600, 1), uid)
        inf = state.infections[uid]
        self.assertIn("foodborne", self.registry.diseases[inf.disease_id].transmissions)
        self.assertEqual(state.player_infections, [uid])


class MetabolismIntegrationTests(unittest.TestCase):
    def test_fullness_prevents_stock_and_time_loss_in_both_paths(self):
        sim, _ = prepared_engine(self)
        pid = sim.player_id
        inv = sim.entities.get(pid, Inventory)
        inv.items = {"core:bread": 2}
        m = sim.food.preview_meal("core:roast", ["core:raw_game_meat"] * 2, sim.clock.minute)
        m.uid = "meal:test"
        sim.state.prepared_meals[m.uid] = m
        sim.state.player_metabolism["stomach_ml"] = metabolism.STOMACH_ML
        before = deepcopy((sim.clock.minute, sim.turn, inv.items, sim.state.to_dict()))
        sim.execute(EatCommand(pid, "core:bread"))
        sim.execute(EatMealCommand(pid, m.uid))
        ctx = SimpleNamespace(sim=sim, registry=sim.registry, player_id=pid, entities=sim.entities)
        term = Keys("1", "END", "\r", "ESC", size=(38, 12))
        self.assertIsNone(choose_food(ctx, term))
        self.assertIn("Too full", "\n".join(term.frames))
        self.assertNotIn("Eat one portion", "\n".join(term.frames))
        self.assertEqual(before, (sim.clock.minute, sim.turn, inv.items, sim.state.to_dict()))

    def test_checkpoint_and_absolute_cadence_survive_mid_digest(self):
        sim, db = prepared_engine(self)
        pid = sim.player_id
        sim.entities.get(pid, Inventory).add("core:bread", 1)
        sim.execute(EatCommand(pid, "core:bread"))
        original = sim.state.player_metabolism
        restored, _ = reload_engine(self, sim, db)
        self.assertEqual(restored.state.player_metabolism, original)
        before = deepcopy(original)
        restored.advance_offline(30, "safe")
        self.assertEqual(restored.state.player_metabolism, before)
        with patch("worldseed.systems.recovery.thermal_conditions", return_value=ThermalConditions(15, 0, True, 0)):
            split, _ = prepared_engine(self)
            split.clock.minute = restored.clock.minute
            split.state.player_metabolism = deepcopy(before)
            for _ in range(180):
                split.clock.minute += 1
                split._update_vitals(1)
            restored.clock.minute += 180
            restored._update_vitals(180)
        self.assertEqual(restored.state.player_metabolism, split.state.player_metabolism)
        self.assertEqual(split.state.player_metabolism["stomach_ml"], 0)

    def test_deficiency_affects_work_and_rest_ui_is_observational(self):
        sim, _ = prepared_engine(self)
        initial = sim._work_minutes(60)
        strength, endurance = sim.player_attribute("strength"), sim.player_attribute("endurance")
        sim.state.player_metabolism.update(protein=0, electrolytes=0, vitamins=0, energy=0)
        self.assertLess(sim.player_attribute("strength"), strength)
        self.assertLess(sim.player_attribute("endurance"), endurance)
        self.assertGreater(sim._work_minutes(60), initial)
        self.assertIn("replenish protein and produce", rest_conditions(sim).blockers)
        before = deepcopy(sim.state.to_dict())
        text = health_screen(sim, 45)
        self.assertIn("Stomach", text)
        self.assertIn("Reduced resistance", text)
        self.assertLessEqual(max(map(len, text.splitlines())), 45)
        self.assertEqual(before, sim.state.to_dict())

    def run_month(self, meals):
        """Isolate food choices with fixed climate and one hour of effort per day."""
        sim, _ = prepared_engine(self)
        pid = sim.player_id
        v = sim.entities.get(pid, Vitals)
        inv = sim.entities.get(pid, Inventory)
        inv.items = dict(Counter(list(meals.values()) * 30))
        inv.add("core:clean_water", 100)
        body = sim.state.player_metabolism
        with patch("worldseed.systems.recovery.thermal_conditions", return_value=ThermalConditions(15, 0, True, 0)), \
             patch.object(sim.environment.weather, "at", return_value={"rain": 0}):
            for h in range(30 * 24):
                if h % 24 in meals:
                    self.assertTrue(sim._eat(EatCommand(pid, meals[h % 24])))
                if h % 24 == 8:
                    metabolism.exert(sim.state, 60)
                if v.thirst >= 25:
                    self.assertGreater(sim._drink(DrinkCommand(pid)), 0)
                sim.clock.minute += 60
                sim.state.clock_minute = sim.clock.minute
                sim._update_vitals(60)
                if sim.clock.minute % 1440 == 0:
                    sim.nutrition.daily_update(sim.clock.minute)
                    self.assertTrue(metabolism.valid(body))
        self.assertEqual(set(inv.items), {"core:clean_water"})
        self.assertEqual(v.hp, v.max_hp)
        self.assertLessEqual(len(sim.state.player_diet_history), 300)
        return dict(energy=body["energy"], vitamins=body["vitamins"], protein=body["protein"],
                    strength=sim.player_attribute("strength"), thirst=v.thirst,
                    water=100 - inv.count("core:clean_water"), healing=metabolism.healing_percent(sim.state))

    def test_thirty_days_of_varied_rations_versus_grain_alone(self):
        varied = self.run_month({0: "core:bread", 4: "core:beans", 8: "core:turnip",
                                 12: "core:cooked_meat", 16: "core:berries"})
        grain = self.run_month({h: "core:wheat" for h in range(0, 24, 2)})
        for key in ("energy", "vitamins", "protein", "strength", "healing"):
            self.assertGreater(varied[key], grain[key], key)
        self.assertLess(varied["water"], grain["water"])
