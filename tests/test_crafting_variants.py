"""Crafting tiers spend real stock and survive interrupted work."""
from copy import deepcopy
from fractions import Fraction
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault("SDL_VIDEODRIVER","dummy")
os.environ.setdefault("SDL_AUDIODRIVER","dummy")

from tests import test_interior_workstation_ui as stations
from worldseed.app import _crafting_menu_graphical, _recipe_ui_data
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CraftCommand
from worldseed.sim.engine import Simulation
from worldseed.systems import craft_projects, crafting_variants, work_queue
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.metallurgy import MetallurgySystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.material_choices import next_preference, terminal_material_detail
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.recipe_orders import terminal_order_rows


SWORD = "core:iron_sword"
AXE = "core:craft_felling_axe"
FORGE = {"core:forge"}


class CraftingVariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def bench(self, state=None):
        state = state or LivingWorldState(player_knowledge=["tech:smelting"])
        reg, seed = self.registry, b"gear-variants"
        art = ArtifactSystem(state, reg, seed)
        craft = CraftingSystem(state, reg, art, MetallurgySystem(state, reg, seed))
        return SimpleNamespace(state=state, player_pos=WorldPos(0, 0), artifacts=art,
                               building=SimpleNamespace(nearby_station_ids=lambda pos: FORGE),
                               crafting=craft, registry=reg)

    def quote(self, sim, bag, rid, preference="auto"):
        recipe = self.registry.recipes[rid]
        before = deepcopy(sim.state.to_dict()), dict(bag.items)
        data = _recipe_ui_data(self.registry, sim, bag, [recipe], material_preference=preference)
        self.assertEqual((sim.state.to_dict(), bag.items), before)
        return data['recipes'][rid]

    def test_six_sword_blades_match_display_and_actual_cost(self):
        for tier, stock in [
            ("wood", {"core:wood": 2}),
            ("crude_metal", {"core:metal_scraps": 20}),
            ("copper", {"core:copper_ingot": 1}),
            ("iron", {"core:iron_bloom": 1}),
            ("bronze", {"core:copper_ingot": 1, "core:metal_scraps": 2}),
            ("steel", {"core:steel_billet": 1}),
        ]:
            with self.subTest(tier=tier):
                sim = self.bench()
                costs = {"core:wood": 1, "core:hide": 1, **stock}
                bag = Inventory(dict(costs))
                quote = self.quote(sim, bag, SWORD, tier)
                self.assertTrue(quote["ready"], quote["missing"])
                self.assertEqual(quote["consumed"], costs)
                row, = quote["outputs"]
                self.assertEqual(row["material"], "core:" + tier)
                self.assertIn("Sword", row["name"])
                ok, why, _ = sim.crafting.craft(SWORD, bag, FORGE, preference=tier)
                self.assertTrue(ok, why)
                self.assertEqual(bag.items, {SWORD: 1})
                item, = sim.state.artifacts.values()
                self.assertEqual((item.material, item.quality), (row["material"], row["quality"]))
                self.assertEqual(item.components["body"]["material"], row["material"])
                self.assertIn(item.name, why)
                self.assertIn(item.components["gear"]["rarity"], why)
                if tier == "wood":
                    self.assertNotIn("metallurgy", item.components)
                effects = sim.artifacts.describe_effects(item)
                for key in ("damage_percent", "durability_percent", "value_percent"):
                    self.assertEqual(effects[key], row[key] + item.components["gear"]["traits"].get(key, 0))
                self.assertEqual(validate_sim_state(sim.state.to_dict()), [])

    def test_explicit_tier_cannot_bypass_station_knowledge_discovery_or_stock(self):
        sim = self.bench()
        bag = Inventory({"core:wood": 1, "core:hide": 1, "core:copper_ingot": 1})
        before = dict(bag.items)
        for rid, stations, pref in ((SWORD, set(), "copper"), (SWORD, FORGE, "bronze"),
                                    (SWORD, FORGE, "unobtainium"), ("core:club", FORGE, "steel")):
            self.assertFalse(sim.crafting.craft(rid, bag, stations, preference=pref)[0])
        sim.state.player_knowledge.clear()
        self.assertFalse(sim.crafting.craft(SWORD, bag, FORGE, preference="copper")[0])
        sim.state.player_knowledge.append("tech:smelting")
        sim.state.player_crafting_discovery_enabled = True
        self.assertFalse(sim.crafting.craft(SWORD, bag, FORGE, preference="copper")[0])
        self.assertEqual((bag.items, sim.state.artifacts), (before, {}))

    def test_bronze_axe_batch_reloads_reserved_stock_and_metal_grade_once(self):
        sim = self.bench()
        stock = {"core:copper_ingot": 4, "core:metal_scraps": 8,
                 "core:hardwood_blank": 2, "core:leather_lace": 4}
        bag = Inventory(stock.copy())
        for grade in range(81,85):
            sim.crafting.metallurgy._create_batch("core:copper_ingot", "player", "core:copper",
                                                  1800, 25, 0, 80, grade, 0, [])
        ok, reason, _ = sim.crafting.craft(AXE, bag, set(), preference="bronze", batches=2,
                                           reserve_minutes=40)
        self.assertTrue(ok, reason)
        self.assertEqual(bag.items, {})
        job = bag.projects[AXE]
        self.assertEqual(job["inputs"], stock)
        self.assertTrue(craft_projects.valid(bag.projects))
        self.assertTrue(work_queue.valid_queue([dict(kind="craft", id=AXE, count=2, preference="bronze")]))
        sim = self.bench(LivingWorldState.from_dict(sim.state.to_dict()))
        job = sim.state.player_unfinished_crafts[AXE]
        job["spent"] = job["total"]
        self.assertTrue(sim.crafting.finish_project(AXE, bag, 100)[0])
        self.assertFalse(sim.crafting.finish_project(AXE, bag, 101)[0])
        self.assertEqual(bag.items, {"core:felling_axe": 2})
        self.assertEqual(len(sim.state.artifacts), 2)
        self.assertFalse(sim.state.metal_batches)
        for item in sim.state.artifacts.values():
            self.assertEqual(item.material, "core:bronze")
            self.assertEqual(sorted(r["quality"] for r in item.components["crafting"]["ingredients"]
                                    if r["id"] == "core:copper_ingot"), list(range(81,85)))

    def test_both_material_controls_offer_tiers_and_avoid_revealing_missing_stock(self):
        sim = self.bench()
        recipe = self.registry.recipes[AXE]
        bag = Inventory({"core:hardwood_blank": 1, "core:leather_lace": 2,
                         "core:copper_ingot": 2, "core:metal_scraps": 4})
        quote = self.quote(sim, bag, AXE)
        self.assertTrue(quote["ready"], quote["missing"])
        self.assertEqual(quote["material_preference"], "copper")
        self.assertEqual(next_preference(quote), "bronze")
        self.assertEqual(len(terminal_order_rows(recipe, quote, bag, self.registry, "Make")), 1)
        details = " ".join(terminal_material_detail(quote, "bronze"))
        self.assertIn("Copper Ingot ×2", details)
        self.assertIn("Metal Scraps ×4", details)
        self.assertNotIn("Steel", details)
        self.assertNotIn("steel", str(quote["material_choices"]))
        bag.add("core:iron_tool_blank", 2)
        quote = self.quote(sim, bag, AXE, "bronze")
        self.assertEqual(next_preference(quote), "iron")

    def test_long_sickle_inherits_the_consumed_blade_material(self):
        sim = self.bench()
        bag = Inventory({"core:steel_billet": 1, "core:tool_handles": 1, "core:leather_grip_wrap": 1,
                         "core:hardened_leather": 1, "core:tempered_spring": 1})
        ok, why, _ = sim.crafting.craft("core:craft_harvest_sickle", bag, set(), preference="steel")
        self.assertTrue(ok, why)
        upgrade = "core:craft_winnowing_sickle"
        output, = self.quote(sim, bag, upgrade)["outputs"]
        self.assertEqual(output["name"], "Steel Long Sickle")
        ok, why, _ = sim.crafting.craft(upgrade, bag, set())
        self.assertTrue(ok, why)
        self.assertEqual(bag.items, {"core:winnowing_sickle": 1})
        rebuilt, = [a for a in sim.state.artifacts.values() if a.owner == "player"]
        self.assertEqual((rebuilt.material, rebuilt.components["gear"]["base"]), ("core:steel", output["name"]))

    @unittest.skipUnless(PygameTerminal.available(), "requires pygame-ce")
    def test_workbench_keyboard_cannot_bypass_the_anvil_with_an_alloy(self):
        term = PygameTerminal(800, 550)
        term.enter()
        self.addCleanup(term.restore)
        for tab in ("recipes", "workshops"):
            with self.subTest(tab=tab):
                stock = {"core:copper_ingot": 1, "core:metal_scraps": 2, "core:wood": 1, "core:hide": 1}
                sim, _, _, inv, messages = stations.InteriorWorkstationUITests.fixture(
                    self, "core:forge_piece", stock)
                sim.crafting.artifact_system = ArtifactSystem(sim.state, self.registry, b"alloy-panel")
                sim.state.player_discovered_recipes = [SWORD]
                sim.state.player_knowledge = ["tech:smelting"]
                commands = []
                def execute(cmd):
                    commands.append(cmd)
                    Simulation._craft(sim,cmd)
                sim.execute = execute
                events = iter(("m","c","ESC"))
                term.read_key = lambda: next(events)
                ctx = SimpleNamespace(sim=sim,registry=self.registry,entities=sim.entities,player_id=sim.player_id)
                _crafting_menu_graphical(ctx,term,initial_tab=tab,initial_station="core:forge")
                self.assertEqual(commands,[],messages)
                self.assertEqual(inv.items,stock)
                self.assertFalse(sim.state.artifacts)
                ok,reason=sim.crafting.can_craft(SWORD,inv,FORGE,preference="bronze")
                self.assertFalse(ok)
                self.assertIn("anvil",reason)

    def test_every_metal_pattern_preserves_other_parts_and_accepts_all_five_metals(self):
        supported = []
        for recipe in self.registry.recipes.values():
            tiers = crafting_variants.options(recipe, self.registry)
            if not tiers:
                continue
            supported.append(recipe.id)
            for pref in crafting_variants.METALS:
                with self.subTest(recipe=recipe.id, tier=pref):
                    self.assertIn(pref, tiers)
                    selected = crafting_variants.select(recipe, self.registry, pref)
                    self.assertEqual((selected.station, selected.knowledge, selected.catalysts),
                                     (recipe.station, recipe.knowledge, recipe.catalysts))
                    self.assertTrue(selected.inputs.keys() <= self.registry.items.keys())
                    mass = sum(self.registry.items[k].mass_g*n for k,n in selected.inputs.items())
                    for tag, qty in selected.input_tags.items():
                        mass += qty*min(Fraction(item.mass_g,selected.input_units.get(item.id,1))
                                        for item in self.registry.items.values() if tag in item.tags)
                    self.assertLessEqual(sum(self.registry.items[k].mass_g*n
                                             for k,n in selected.outputs.items()), mass)
                    for iid, count in recipe.inputs.items():
                        if iid not in crafting_variants.HEADS and iid not in crafting_variants.EDGE_PARTS.get(
                                next(iter(recipe.outputs)), ()):
                            self.assertGreaterEqual(selected.inputs[iid], count)
        self.assertIn(AXE, supported)
        self.assertIn(SWORD, supported)

    def test_nonmetal_tool_keeps_primary_material_and_earns_skill_quality(self):
        rid = "core:bone_needle"
        low, high = self.bench(), self.bench()
        for skill, sim in [(0, low), (6, high)]:
            bag = Inventory({"core:bone": 1, SWORD: 1})
            sim.state.player_readied_weapon = SWORD
            self.assertTrue(sim.crafting.craft(rid, bag, {"core:workbench"}, skill_level=skill)[0])
            self.assertEqual(len(sim.state.artifacts), 2)
            for item in sim.state.artifacts.values():
                self.assertEqual(item.material, "core:bone")
                self.assertEqual(item.components["gear"]["origin"], "craft")
                self.assertTrue(sim.artifacts.material_quality_enabled(item))
        self.assertGreater(high.artifacts.best_quality(rid), low.artifacts.best_quality(rid))
