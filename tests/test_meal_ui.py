"""Inspect a prepared meal through the same menu routes as the player."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.clock import GameClock
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import CookMealCommand, EatCommand, EatMealCommand
from worldseed.systems.food import CookingSystem, NutritionSystem
from worldseed.systems.state import LivingWorldState, StructureInstance, pos_key
from worldseed.systems.water_access import WaterAccess
from worldseed.ui.meal_menu import _meal_details, choose_food, choose_recipe
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.widgets import MenuRow


class Keys:
    def __init__(self, *keys, size=(72, 19)):
        self.keys = iter(keys)
        self.size = lambda: size
        self.frames = []

    def read_key(self):
        return next(self.keys)

    def present(self, frame):
        self.frames.append(frame)


class MealMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.inv = Inventory({"core:raw_game_meat": 3, "core:clay_pot": 1, "core:clean_water": 1})
        food = CookingSystem(self.state, self.registry, NutritionSystem(self.state, self.registry))
        self.vitals = Vitals(hunger=6, thirst=9)
        self.sim = SimpleNamespace(state=self.state, clock=GameClock(), food=food, cooking_minutes=lambda base: base,
                                   combat_active=lambda: False)
        self.ctx = SimpleNamespace(sim=self.sim, registry=self.registry, player_id=1,
                                   entities=SimpleNamespace(get=lambda _, kind: self.inv if kind is Inventory else self.vitals))
        self.ingredients = ["core:raw_game_meat"] * 3

    def meal(self, uid="meal:1"):
        meal = self.sim.food.preview_meal("core:stew", self.ingredients, self.sim.clock.minute)
        meal.uid = uid
        self.state.prepared_meals[uid] = meal
        return meal

    def snapshot(self):
        return deepcopy((self.state.to_dict(), self.inv.items, self.vitals, self.sim.clock.minute))

    def test_review_cook_cancel_restores_ingredients_and_confirm_returns_one_command(self):
        before = self.snapshot()
        term = Keys("1", "1", "1", "UI_SELECT:1", "HOME", "\r", "ESC", "\r", "UI_SELECT:0")
        command = choose_recipe(self.ctx, term, [("core:stew", "Stew")], {"core:campfire"},
                                WaterAccess(flask_hydration=self.registry.items["core:clean_water"].hydration))
        self.assertEqual(command, CookMealCommand(1, "core:stew", tuple(self.ingredients)))
        self.assertEqual(term.frames[5], term.frames[7])
        for text in ("527 kcal", "526 kcal", "50 min", "Uses 1 carried clean water", "Expires", "35h 10m left"):
            self.assertIn(text, term.frames[-1])
        self.assertEqual(before, self.snapshot())

    def test_soonest_expiry_first_escape_restores_row_and_reading_is_free(self):
        later = self.meal()
        first = self.meal("meal:2")
        first.spoil_minute -= 65
        before = self.snapshot()
        term = Keys("DOWN", "\r", "ESC", "\r", "\r")
        self.assertEqual(choose_food(self.ctx, term), EatMealCommand(1, later.uid))
        self.assertLess(term.frames[0].index("34h 55m"), term.frames[0].index("36h"))
        self.assertEqual(term.frames[1], term.frames[3])
        self.assertIn(GameClock(later.spoil_minute).label(), term.frames[2])
        self.assertEqual(before, self.snapshot())

    def test_small_terminal_reflows_both_portions_and_spoiled_food_has_no_commit(self):
        self.meal().spoil_minute = self.sim.clock.minute
        before = self.snapshot()
        term = Keys("1", "PGDN", "END", "\r", "ESC", size=(36, 12))
        self.assertIsNone(choose_food(self.ctx, term))
        text = "\n".join(term.frames)
        for label in ("Spoiled", "527 kcal", "526 kcal", "fiber", "Enter · Back"):
            self.assertIn(label, text)
        self.assertNotIn("Eat one portion", text)
        for frame in term.frames:
            self.assertLessEqual(len(frame.splitlines()), 12, frame)
            self.assertLessEqual(max(map(len, frame.splitlines())), 36)
        self.assertEqual(before, self.snapshot())

    def test_next_portion_caps_before_both_clock_boundaries(self):
        self.meal()
        self.sim.clock.minute = 598
        before = self.snapshot()
        term = Keys("1", "ESC", "ESC")
        self.assertIsNone(choose_food(self.ctx, term))
        self.assertIn("After 5 min · Food 94 to 99 · Water 91 to 96", term.frames[1])
        self.assertEqual(before, self.snapshot())

    def test_pack_food_and_empty_pack(self):
        term = Keys("1", "\r")
        self.assertEqual(choose_food(self.ctx, term), EatCommand(1, self.ingredients[0]))
        self.assertIn("No expiry recorded", term.frames[-1])
        self.inv.items.clear()
        term = Keys("ESC")
        self.assertIsNone(choose_food(self.ctx, term))
        self.assertIn("No food", term.frames[-1])

    def test_health_route_keeps_wound_selection_and_shows_missing_cost_without_commit(self):
        sim, _ = prepared_engine(self)
        ctx = SimpleNamespace(sim=sim, registry=sim.registry, player_id=sim.player_id, entities=sim.entities)
        sim.state.player_wounds = [dict(part="hand", bleeding=2), dict(part="leg", fracture=True)]
        term = Keys("7", "DOWN", "\r", "ESC", "ESC", "ESC")
        with patch.object(sim, "execute") as execute:
            self.assertEqual(app._handle_menu(ctx, term, "f"), app.UI_BACK)
            execute.assert_not_called()
        self.assertIn("Need 1", term.frames[3])
        self.assertEqual(term.frames[2], term.frames[4])
        self.assertIn("> 7.", term.frames[5])
        sim.entities.get(sim.player_id, Inventory).add("core:splint", 1)
        app._handle_menu(ctx, Keys("7", "2", "1"), "f")
        self.assertTrue(sim.state.player_wounds[1]["splinted"])
        self.assertFalse(sim.entities.get(sim.player_id, Inventory).count("core:splint"))

    def test_action_hub_cook_eat_reload_finish_then_read_diet(self):
        sim, db = prepared_engine(self)
        ctx = SimpleNamespace(sim=sim, registry=sim.registry, player_id=sim.player_id, entities=sim.entities)
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.items = dict(self.inv.items)
        p = sim.player_pos.moved(1, 0)
        sim.state.structures[pos_key(p.x,p.y,p.z)] = StructureInstance("core:campfire",p.x,p.y,p.z)
        method_key = str(list(sim.registry.cooking_methods).index("core:stew") + 1)
        keys = Keys("3", "3", method_key, "1", "1", "2", "1", "\r")
        app._action_palette(ctx, keys)
        self.assertEqual(inv.items, {"core:clay_pot": 1})
        batch = next(iter(sim.state.prepared_meals.values()))
        self.assertIn(GameClock(batch.spoil_minute).label(), keys.frames[-1])
        app._handle_menu(ctx, Keys("1", " ", "RIGHT", "ESC", "ESC"), "e")
        self.assertEqual(batch.portions, 2)
        app._action_palette(ctx, Keys("2", "1", "1", "UI_SELECT:0"))
        self.assertEqual(batch.portions, 1)
        ctx.sim, _ = reload_engine(self, sim, db)
        ctx.entities = ctx.sim.entities
        app._handle_menu(ctx, Keys("1", "\r"), "e")
        self.assertEqual([r["calories"] for r in ctx.sim.state.player_diet_history], [527, 526])
        self.assertFalse(ctx.sim.state.prepared_meals)
        before = deepcopy(ctx.sim.state.to_dict())
        term = Keys("2", "PGDN", "ESC", "ESC", size=(80, 24))
        app._handle_menu(ctx, term, "f")
        self.assertIn("1053 kcal", "\n".join(term.frames))
        self.assertEqual(before, ctx.sim.state.to_dict())

    @unittest.skipUnless(PygameTerminal.available(), "requires pygame-ce")
    def test_meal_buttons_stay_in_view_and_expired_food_has_only_back(self):
        term = PygameTerminal(1280, 720)
        pg = term.pg
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            pg.init()
            self.addCleanup(pg.quit)
            term.clock = Mock()
            meal = self.meal()
            for size in ((640, 480), (1280, 720), (1920, 1080)):
                term.screen = pg.display.set_mode(size)
                term._rebuild_fonts()
                for now in (meal.spoil_minute - 1, meal.spoil_minute):
                    details = _meal_details(meal, now)
                    term.present_feature_menu("meal_details", "Portions", [MenuRow("commit", "Eat one portion")],
                                              0, data=details)
                    targets = {token for rect, token in term._pointer_targets}
                    self.assertIn("ESC", targets)
                    self.assertEqual("UI_SELECT:0" in targets, now < meal.spoil_minute)
                    for rect, token in term._pointer_targets:
                        self.assertTrue(term.screen.get_rect().contains(rect), (size, token, rect))
