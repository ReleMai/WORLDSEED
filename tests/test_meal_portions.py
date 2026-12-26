"""Batch totals survive serving, expiry and a real SQLite checkpoint."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.database import WorldDatabase
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import EatCommand, EatMealCommand
from worldseed.systems.food import CookingSystem, NutritionSystem, NUTRIENTS, serving
from worldseed.systems.state import LivingWorldState


class MealPortionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.vitals = Vitals(hunger=100, thirst=100)
        self.nutrition = NutritionSystem(self.state, self.registry)
        self.food = CookingSystem(self.state, self.registry, self.nutrition)
        self.ingredients = ["core:raw_game_meat"] * 3

    def stew(self, food, now=100):
        inv = Inventory({"core:raw_game_meat": 3, "core:clay_pot": 1})
        ok, msg, _, uid = food.cook("core:stew", self.ingredients, inv, {"core:campfire"}, True, now)
        self.assertTrue(ok, msg)
        self.assertEqual(inv.items, {"core:clay_pot": 1})
        return food.state.prepared_meals[uid]

    def test_riverbank_food_balance_applies_to_new_meals_only(self):
        onion = 'core:wild_onion'
        self.nutrition.consume_item(onion, self.vitals, 480)
        self.assertEqual(self.vitals.hunger, 94)
        preview = self.food.preview_meal('core:roast', [onion, onion], 480)
        self.assertEqual((preview.satiety, preview.calories), (13, 138))
        preview.uid, preview.satiety = 'meal:legacy', 23
        self.state.prepared_meals[preview.uid] = preview
        restored = LivingWorldState.from_dict(self.state.to_dict())
        saved = restored.prepared_meals[preview.uid]
        NutritionSystem(restored, self.registry).consume_meal(saved, self.vitals, 485)
        self.assertEqual(self.vitals.hunger, 71)

    def test_every_stat_and_bonus_is_split_once_even_with_odd_values(self):
        before = self.state.to_dict()
        preview = self.food.preview_meal("core:stew", self.ingredients, 100)
        self.assertEqual(before, self.state.to_dict())
        meal = self.stew(self.food)
        self.assertEqual([serving(preview, i)["calories"] for i in (0, 1)], [527, 526])
        self.assertEqual(preview.spoil_minute, meal.spoil_minute)
        meal.food_groups["fruit"] = 1
        meal.effects["warming"] = 5
        portions = [serving(meal, i) for i in (0, 1)]
        for key in NUTRIENTS:
            self.assertEqual(sum(p[key] for p in portions), getattr(meal, key))
        for key, amount in meal.effects.items():
            self.assertEqual(sum(p["effects"].get(key, 0) for p in portions), amount)
        for part in portions:
            self.assertEqual(serving(meal), part)
            self.nutrition.consume_meal(meal, self.vitals, 200)
        self.assertEqual(self.vitals.hunger, max(0, 100 - preview.satiety))
        self.assertEqual(self.vitals.thirst, max(0, 100 - preview.hydration))
        self.assertEqual(sum(r["groups"].get("fruit", 0) for r in self.state.player_diet_history), 1)
        self.assertNotIn(meal.uid, self.state.prepared_meals)
        self.nutrition.consume_meal(meal, self.vitals, 201)
        self.assertEqual(self.nutrition.seven_day_totals(201)["calories"], preview.calories)
        self.assertEqual(len(self.state.player_diet_history), 2)

    def test_expiry_boundary_and_legacy_no_deadline(self):
        meal = self.stew(self.food)
        self.nutrition.consume_meal(meal, self.vitals, meal.spoil_minute - 1)
        before = self.state.to_dict(), deepcopy(self.vitals)
        self.assertIn("spoiled", self.nutrition.consume_meal(meal, self.vitals, meal.spoil_minute))
        self.assertEqual(before, (self.state.to_dict(), self.vitals))
        raw = self.state.to_dict()
        saved = raw["prepared_meals"][meal.uid]
        del saved["spoil_minute"], saved["batch_portions"]
        legacy = LivingWorldState.from_dict(raw)
        old = legacy.prepared_meals[meal.uid]
        self.assertEqual(serving(old)["calories"], 526)
        self.assertFalse(old.spoiled(99999))
        self.assertFalse(validate_sim_state(raw))
        saved["batch_portions"] = 0
        saved["spoil_minute"] = -1
        issues = validate_sim_state(raw)
        self.assertTrue(any("meal portions" in i for i in issues))
        self.assertTrue(any("meal expiry" in i for i in issues))

    def camp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        fixture = build_fixture("camp", self.registry, Path(directory.name), width=640, height=480)
        self.addCleanup(fixture.close)
        sim = fixture.sim
        return app.GameContext(fixture.db, self.registry, fixture.world, sim.entities, sim, sim.player_id)

    def test_eat_checkpoint_reload_remaining_portion_matches_batch(self):
        ctx = self.camp()
        meal = self.stew(ctx.sim.food, ctx.sim.clock.minute)
        ctx.sim.execute(EatMealCommand(ctx.player_id, meal.uid))
        app._save(ctx, backup=False)
        db = WorldDatabase.open(ctx.db.path)
        try:
            self.assertEqual(db.verify(), [])
            restored = LivingWorldState.from_dict(db.load_sim_state())
        finally:
            db.close()
        remainder = restored.prepared_meals[meal.uid]
        nutrition = NutritionSystem(restored, self.registry)
        self.assertEqual(remainder.portions, 1)
        self.assertEqual(remainder.spoil_minute, meal.spoil_minute)
        nutrition.consume_meal(remainder, self.vitals, ctx.sim.clock.minute)
        self.assertEqual([r["calories"] for r in restored.player_diet_history], [527, 526])
        self.assertFalse(restored.prepared_meals)

    def test_rejection_is_free_and_time_prunes_expired_player_food(self):
        sim = self.camp().sim
        meal = self.stew(sim.food, sim.clock.minute)
        start = sim.clock.minute, sim.turn
        sim.execute(EatMealCommand(sim.player_id + 1, meal.uid))
        meal.spoil_minute = sim.clock.minute
        sim.execute(EatMealCommand(sim.player_id, meal.uid))
        self.assertEqual(start, (sim.clock.minute, sim.turn))
        self.assertEqual(meal.portions, 2)
        self.assertFalse(sim.state.player_diet_history)
        meal.spoil_minute += 2
        sim._advance_time(1)
        self.assertIn(meal.uid, sim.state.prepared_meals)
        sim._advance_time(1)
        self.assertNotIn(meal.uid, sim.state.prepared_meals)
        meal = self.stew(sim.food, sim.clock.minute)
        meal.spoil_minute = sim.clock.minute + 2
        sim.advance_offline(3, "safe")
        self.assertNotIn(meal.uid, sim.state.prepared_meals)

    def test_missing_or_wrong_actor_pack_food_is_free_and_history_survives_reload(self):
        sim = self.camp().sim
        inv = sim.entities.get(sim.player_id, Inventory)
        iid = "core:wild_carrot"
        inv.items.pop(iid, None)
        before = sim.clock.minute, sim.turn
        sim.execute(EatCommand(sim.player_id, iid))
        inv.add(iid, 1)
        sim.execute(EatCommand(sim.player_id + 1, iid))
        self.assertEqual(before, (sim.clock.minute, sim.turn))
        self.assertEqual(inv.count(iid), 1)
        self.assertFalse(sim.state.player_diet_history)
        sim.execute(EatCommand(sim.player_id, iid))
        self.assertEqual(inv.count(iid), 0)
        self.assertEqual(len(sim.state.player_diet_history), 1)
        for i in range(301):
            self.nutrition.consume_item(iid, self.vitals, i)
        restored = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(len(restored.player_diet_history), 300)
        self.assertEqual(restored.player_diet_history, self.state.player_diet_history)
