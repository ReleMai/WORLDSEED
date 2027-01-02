"""Spoiler-safe experiment feedback and projection-scoped crafting queries."""
from copy import copy
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.crafting_ingredients import token_matches
from worldseed.systems.state import LivingWorldState


class CraftingQueryTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.content = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.registry = copy(self.content)
        self.registry.recipes = self.content.recipes.copy()
        self.registry.items = self.content.items.copy()
        self.state = LivingWorldState(player_crafting_discovery_enabled=True)
        self.craft = CraftingSystem(self.state, self.registry)

    def test_carried_pools_match_all_original_clues_in_one_pass(self):
        items = ["core:stone", "core:stone_flake", "core:plant_cordage", "core:brush",
                 "core:hardwood_blank", "core:tool_handles", "core:plant_scraps"]
        with patch.object(self.craft, "discovery_signature", wraps=self.craft.discovery_signature) as read:
            pools = self.craft.discovery_pools(reversed(items))
            self.assertEqual(read.call_count, len(self.registry.recipes))
        for item in items:
            direct = sorted(r.id for r in self.registry.recipes.values()
                            if any(token_matches(t, item, self.registry)
                                   for t in self.craft.discovery_signature(r)))
            self.assertEqual([r.id for r in pools[item]], direct)
        knife = self.registry.recipes["core:stone_knife"]
        self.assertIn(knife, pools["core:hardwood_blank"])
        blank = self.registry.items["core:hardwood_blank"]
        self.registry.items[blank.id] = replace(blank, tags=())
        self.assertNotIn(knife, self.craft.recipe_pool_for_item(blank.id))

    def test_status_respects_knowledge_station_quantity_and_legacy(self):
        recipe = replace(self.registry.recipes["core:soap"], knowledge="test:fact")
        self.registry.recipes = {recipe.id: recipe}
        inv = Inventory({"core:wood": 1, "core:fiber": 1})
        status = self.craft.experiment_status
        self.assertEqual(status((), inv)["state"], "empty")
        self.assertEqual(status(("core:wood",)*2, inv)["state"], "invalid")
        self.assertEqual(status(("core:wood",), inv)["state"], "none")
        self.state.player_knowledge.append(recipe.knowledge)
        self.assertEqual(status(("core:wood",), inv, "core:forge")["state"], "none")
        self.assertEqual(status(("core:wood",), inv)["state"], "partial")
        self.state.player_crafting_discovery_enabled = False
        self.assertEqual(status(tuple(inv.items), inv)["state"], "legacy")
        self.assertEqual(self.craft.pot_candidates(tuple(inv.items), inv), [])

    def test_workshop_clue_at_capacity_survives_reload_and_preserves_samples(self):
        recipe = self.registry.recipes["core:soap"]
        self.registry.recipes = {recipe.id: recipe}
        inv = Inventory({"core:wood": 1, "core:fiber": 1})
        samples = tuple(inv.items)
        self.state.player_crafting_hints = [
            dict(recipe_id=f"test:prior{i}", station_id=recipe.station, item_id=samples[0])
            for i in range(200)]
        before = dict(inv.items)
        proposal = self.craft.experiment_status(samples, inv)
        self.assertEqual(proposal["state"], "ready")
        self.assertNotIn(recipe.name, str(proposal))
        self.assertNotIn(recipe.station, str(proposal))
        self.assertTrue(self.craft.combine_in_pot(samples, inv, b"field")[0])
        self.assertEqual(inv.items, before)
        self.assertFalse(self.state.player_discovered_recipes)
        self.assertEqual(len(self.state.player_crafting_hints), 200)
        state = LivingWorldState.from_dict(self.state.to_dict())
        craft = CraftingSystem(state, self.registry)
        clue = craft.experiment_status(samples, inv)
        self.assertEqual((clue["state"], clue["hint_station"]), ("hint", recipe.station))
        self.assertNotIn(recipe.name, str(clue))
        self.assertEqual(craft.experiment_status(samples, inv, recipe.station)["state"], "ready")
        self.assertTrue(craft.combine_in_pot(samples, inv, b"field", station_id=recipe.station)[0])
        self.assertEqual(inv.count("core:soap"), 0)
        self.assertTrue(all(inv.count(i)>0 for i in samples))
        self.assertEqual(state.player_discovered_recipes, [recipe.id])

    def test_a_known_match_does_not_hide_remaining_outcomes_or_reveal_names(self):
        samples = ("core:stone",)
        inv = Inventory({"core:stone": 2})
        options = self.craft.pot_candidates(samples, inv)
        self.assertGreater(len(options), 1)
        self.state.player_discovered_recipes = [options[0].id]
        before = self.state.to_dict()
        status = self.craft.experiment_status(samples, inv)
        self.assertEqual(status["state"], "ready")
        self.assertEqual(status["known_exact"], [options[0].name])
        self.assertEqual(status["candidates"], len(self.craft.pot_candidates(samples, inv)))
        self.assertEqual(self.state.to_dict(), before)
        self.state.player_discovered_recipes = [r.id for r in options]
        self.assertEqual(self.craft.experiment_status(samples, inv)["state"], "known")

    def test_readiness_shares_only_current_projection_tool_levels(self):
        rid = "core:short_bow"
        inv = Inventory({"core:plant_cordage": 2, "core:wood": 1})
        self.state.player_discovered_recipes = [rid]
        cache = {}
        with patch.object(self.craft, "_best_quality", wraps=self.craft._best_quality) as quality:
            for _ in range(2):
                missing = self.craft.missing_requirements(rid, inv, set(), known={rid}, tool_cache=cache)
                self.assertIn("Equipped cut quality 0/1", missing)
            self.assertEqual(quality.call_count, 1)
        inv.add("core:stone_knife", 1)
        self.assertIn("Equipped cut quality 0/1", self.craft.missing_requirements(rid, inv, set()))
        self.state.player_readied_weapon = "core:stone_knife"
        self.assertEqual(self.craft.missing_requirements(rid, inv, set(), tool_cache={}), [])
        self.state.player_discovered_recipes.clear()
        self.assertIn("recipe not yet discovered", self.craft.missing_requirements(rid, inv, set()))

    def test_tree_exposes_only_learned_parent_links(self):
        self.state.player_discovered_recipes = ["core:stone_knife"]
        rows = {rid: parents for rid, _, parents in self.craft.discovery_tree_rows()}
        self.assertEqual(rows["core:stone_knife"], "")
        self.state.player_discovered_recipes.append("core:stone_flake")
        rows = {rid: parents for rid, _, parents in self.craft.discovery_tree_rows()}
        self.assertEqual(rows["core:stone_knife"], "core:stone_flake")
