"""Foraged ingredients, raw assemblies and servings use ordinary crafting and diet state."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests.test_homestead_safety import prepared_engine
from tests.test_meal_ui import Keys
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import CraftCommand, EatCommand
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.fieldcraft import joint_cuts
from worldseed.systems.food import NutritionSystem
from worldseed.systems.household_economy import food_items
from worldseed.systems.outdoor_trades import PRODUCTS
from worldseed.systems.state import LivingWorldState, StructureInstance, pos_key
from worldseed.ui.meal_menu import choose_food


class PantryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)
        cls.steps = [r for r in cls.reg.recipes.values() if r.id.startswith("core:pantry_")]
        cls.by_output = {iid: r for r in cls.steps for iid in r.outputs}

    def test_all_meals_have_distinct_raw_assemblies_and_physical_sources(self):
        reg = self.reg
        products = self.by_output
        self.assertEqual(len(products), len(self.steps))
        self.assertEqual(len(products), 44)
        cooked, raw, prepared = ({i for i in products if t in reg.items[i].tags}
                                 for t in ("cooked", "uncooked", "processed"))
        self.assertEqual((len(cooked), len(raw), len(prepared)), (20, 20, 4))
        self.assertEqual(sum("drink" in reg.items[i].tags for i in cooked), 4)
        self.assertEqual({i for end in cooked for i in products[end].inputs}, raw)
        self.assertEqual(len({tuple(sorted(products[i].inputs.items())) for i in raw}), 20)
        wild = {i for node in reg.resources.values() for i in node.yields}
        for i in prepared:
            self.assertLessEqual(products[i].inputs.keys(), wild)
        for i in raw:
            self.assertTrue(products[i].inputs.keys() & prepared, i)

        # Clean water comes from CollectWaterCommand. A large game animal can
        # yield a haunch at a butcher table even without field-cut perks.
        sources = wild | {"core:clean_water"} | set(PRODUCTS.values())
        sources.update(fish.item_id for fish in reg.fish.values())
        sources.update(crop.harvest_item for crop in reg.crops.values())
        for species in reg.species.values():
            cuts = dict(species.carcass)
            sources.update(cuts)
            joint_cuts(cuts, quality=85, table_bonus=15)
            sources.update(cuts)
        for name in ("wholegrain_flour", "bread_dough", "cornmeal", "malted_grain"):
            recipe = reg.recipes["core:craft_" + name]
            self.assertLessEqual(recipe.inputs.keys(), sources)
            sources.update(recipe.outputs)
        self.assertLessEqual({i for r in self.steps for i in r.inputs} - products.keys(), sources)
        self.assertEqual(set(products) & set(food_items(reg)), cooked)

    def test_stages_preserve_mass_nutrients_and_diet_groups(self):
        for r in self.steps:
            with self.subTest(recipe=r.id):
                item = self.reg.items[next(iter(r.outputs))]
                inputs = [(self.reg.items[i], n) for i, n in r.inputs.items()]
                for stat in ("mass_g", "calories", "protein", "carbs", "fat", "fiber", "hydration"):
                    incoming = sum(getattr(i, stat) * n for i, n in inputs)
                    self.assertLessEqual(getattr(item, stat) * r.outputs[item.id], incoming, stat)
                self.assertEqual(set(item.food_groups), {g for i, _ in inputs for g in i.food_groups})
                self.assertGreater(item.calories, 0)
                self.assertEqual(item.nutrition > 0, "cooked" in item.tags)
                if "drink" in item.tags:
                    self.assertGreater(item.hydration, 0)

    def test_each_trial_charges_real_inputs_and_learns_at_the_right_station(self):
        for r in self.steps:
            with self.subTest(recipe=r.id):
                state = LivingWorldState(player_crafting_discovery_enabled=True)
                system = CraftingSystem(state, self.reg, ArtifactSystem(state, self.reg, b"pantry"))
                inv = Inventory(dict(r.inputs))
                samples = system.discovery_examples(r)
                self.assertEqual(Counter(samples), r.inputs)
                self.assertFalse(system.recipe_is_discovered(r.id))
                if r.station:
                    self.assertTrue(system.combine_in_pot(samples, inv, b"cookbook")[0])
                    self.assertEqual(inv.items, r.inputs)
                    self.assertFalse(system.recipe_is_discovered(r.id))
                    self.assertEqual(state.player_crafting_hints[-1]["station_id"], r.station)
                ok, message, _ = system.combine_in_pot(samples, inv, b"cookbook", station_id=r.station or "")
                self.assertTrue(ok, message)
                self.assertTrue(system.recipe_is_discovered(r.id))
                self.assertEqual(inv.items, {next(iter(r.outputs)): 1})
                self.assertFalse(state.artifacts)

    def test_normal_orders_produce_full_batches_and_edible_servings(self):
        for r in self.steps:
            with self.subTest(recipe=r.id):
                state = LivingWorldState()
                system = CraftingSystem(state, self.reg)
                inv = Inventory(dict(r.inputs))
                item = self.reg.items[next(iter(r.outputs))]
                if "cooked" in item.tags:
                    self.assertIn(r.station, ("core:campfire", "core:bakery_oven", "core:brewery_vat"))
                    self.assertFalse(system.craft(r.id, inv, set())[0])
                    self.assertEqual(inv.items, r.inputs)
                ok, message, _ = system.craft(r.id, inv, {r.station} if r.station else set())
                self.assertTrue(ok, message)
                self.assertEqual(inv.items, r.outputs)
                if item.nutrition:
                    body = Vitals(hunger=90, thirst=90)
                    message = NutritionSystem(state, self.reg).consume_item(item.id, body, 0)
                    self.assertIn("You drink" if "drink" in item.tags else "You eat", message)
                    self.assertEqual((body.hunger, body.thirst), (90-item.nutrition, 90-item.hydration))
                    self.assertEqual(state.player_metabolism["digest_calories"], item.calories)

    def test_campfire_punch_from_raw_berries_to_inventory_and_drink_command(self):
        sim, _ = prepared_engine(self)
        pos = sim.player_pos.moved(1, 0)
        sim.state.structures[pos_key(pos.x, pos.y, pos.z)] = StructureInstance("core:campfire", pos.x, pos.y, pos.z)
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.items = {"core:raspberries": 3, "core:clean_water": 1}
        for name in ("pressed_berry_juice", "raspberry_brew_mix", "hot_raspberry_punch"):
            iid = "core:" + name
            sim.execute(CraftCommand(sim.player_id, self.by_output[iid].id))
            self.assertGreater(inv.count(iid), 0)
            if name == "raspberry_brew_mix":
                from worldseed.ui.screens import item_detail_screen
                pack = app._inventory_ui_data(sim.registry, inv, sim)
                self.assertIn("Keeps about 8 hours", pack["items"][iid]["detail_lines"])
                self.assertIn("Keeps about 8 hours", item_detail_screen(sim.registry, sim, inv, iid))
                self.assertFalse(sim._eat(EatCommand(sim.player_id, iid)))
                self.assertEqual(inv.items, {iid: 1})
        self.assertEqual(inv.items, {iid: 2})
        term = Keys("1", "\r", size=(48, 15))
        before = deepcopy(sim.state.to_dict())
        pack = app._inventory_ui_data(sim.registry, inv, sim)
        self.assertEqual(pack["items"][iid]["use_label"], "Use · Drink")
        self.assertIn("Keeps about 1 day", pack["items"][iid]["detail_lines"])
        ctx = SimpleNamespace(sim=sim, registry=sim.registry, player_id=sim.player_id, entities=sim.entities)
        command = choose_food(ctx, term)
        self.assertEqual(command, EatCommand(sim.player_id, iid))
        self.assertIn("Drink one portion", term.frames[-1])
        self.assertEqual(sim.state.to_dict(), before)
        sim.execute(command)
        self.assertEqual(inv.items, {iid: 1})
        self.assertEqual(sim.state.player_diet_history[-1]["calories"], self.reg.items[iid].calories)
