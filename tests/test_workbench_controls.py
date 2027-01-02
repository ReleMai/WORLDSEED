"""Station filters and material-specific order limits use the real workbench command."""
from copy import copy, deepcopy
from dataclasses import replace
from types import SimpleNamespace
import unittest

from tests import test_interior_workstation_ui as stations
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.sim.commands import CraftCommand
from worldseed.sim.engine import Simulation
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.crafting import MAX_BATCHES
from worldseed.ui import unfinished
from worldseed.ui.recipe_orders import RecipeOrder
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.terminal_crafting import terminal_order


AXE = "core:greataxe"
SWORD = "core:iron_sword"
FORGE = "core:forge"


class WorkbenchControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self, *, legacy=True):
        # Only legacy saves can still order metal equipment in batches.
        # Give those saves the same limited catalogue as the discovery test.
        known = [AXE, SWORD, "core:craft_claw_hammer", "core:steel_tower_shield",
                 "core:iron_bloom", "core:weave_cloth", "core:craft_felling_axe"]
        self.registry = copy(type(self).registry)
        if legacy:
            self.registry.recipes = {key:value for key,value in self.registry.recipes.items() if key in known}
        stock = {"core:copper_ingot": 6, "core:metal_scraps": 80, "core:wood": 5,
                 "core:plant_cordage": 4, "core:iron_bloom": 2, "core:steel_billet": 4}
        self.sim, self.plan, self.forge, self.inv, self.messages = stations.InteriorWorkstationUITests.fixture(
            self, "core:forge_piece", stock)
        self.sim.crafting.artifact_system = ArtifactSystem(self.sim.state, self.registry, b"order-controls")
        self.sim.state.player_crafting_discovery_enabled = not legacy
        self.sim.state.player_discovered_recipes = known
        self.sim.state.player_knowledge = ["tech:smelting"]

    def quote(self, rid=AXE, tier="auto", count=1):
        recipe = self.registry.recipes[rid]
        return app._recipe_ui_data(self.registry, self.sim, self.inv, [recipe],
            material_preference=tier, order=RecipeOrder(rid, count))["recipes"][rid]

    def browse(self, tab, events):
        frames, commands = [], []
        sim = self.sim
        def execute(cmd):
            commands.append(cmd)
            Simulation._craft(sim, cmd)
        def present(*args, **kwargs):
            frames.append(kwargs["data"])
        events = iter([*events, "ESC"])
        sim.execute = execute
        term = SimpleNamespace(size=lambda: (110, 32), read_key=lambda: next(events), present_feature_menu=present)
        ctx = SimpleNamespace(sim=sim, registry=self.registry, player_id=sim.player_id, entities=sim.entities)
        app._crafting_menu_graphical(ctx, term, tab, FORGE)
        return frames, commands

    def test_oversized_order_preserves_tier_and_shows_affordable_alternatives(self):
        before = deepcopy(self.sim.state.to_dict()), dict(self.inv.items)
        quote = self.quote(tier="steel", count=4)
        self.assertFalse(quote["ready"])
        self.assertIsNone(quote["consumed"])
        self.assertEqual((quote["max_batches"], quote["outputs"][0]["material"]), (2, "core:steel"))
        self.assertEqual((quote["skill_name"], quote["skill_level"]), ("Crafting", 5))
        self.assertTrue(quote["description"])
        choices = {c["key"]: c for c in quote["material_choices"]}
        self.assertEqual(list(choices), ["crude_metal", "copper", "bronze", "iron", "steel"])
        self.assertEqual({key: c["max_batches"] for key, c in choices.items()},
                         {"iron": 1, "steel": 2, "copper": 3, "bronze": 3, "crude_metal": 2})
        for key, choice in choices.items():
            self.assertEqual(choice["active"], key == "steel")
            self.assertEqual(choice["batches"], choice["max_batches"])
            self.assertEqual(choice["outputs"][0]["material"], "core:" + key)
            self.assertTrue(choice["outputs"][0]["show_finish"])
        self.assertEqual((self.sim.state.to_dict(), self.inv.items), before)

    def test_tiers_are_pinned_per_pattern_only_for_the_current_visit(self):
        self.inv.add("core:tool_handles", 2)
        self.inv.add("core:iron_tool_blank", 2)
        frames, commands = self.browse("workshops", [
            "UI_ACTION:type:weapon", "UI_ACTION:material:steel", "UI_ACTION:batch:max",
            "UI_ACTION:type:tool", "UI_ACTION:material:copper", "UI_ACTION:type:weapon",
        ])
        self.assertEqual(frames[5]["recipes"]["core:craft_claw_hammer"]["material_preference"], "copper")
        axe = frames[6]["recipes"][AXE]
        self.assertEqual((axe["material_preference"], axe["batches"]), ("steel", 2))
        self.assertFalse(commands)
        reopened, _ = self.browse("workshops", ["UI_ACTION:type:weapon"])
        axe = reopened[1]["recipes"][AXE]
        self.assertEqual((axe["material_preference"], axe["batches"]), ("auto", 1))

    def test_station_and_general_max_wait_for_confirmation_then_consume_once(self):
        for tab, action in (("workshops", "workshop_craft"), ("recipes", "craft")):
            with self.subTest(tab=tab):
                if tab == "recipes":
                    self.setUp()
                frames, commands = self.browse(tab, ["UI_ACTION:type:weapon", "UI_ACTION:material:copper",
                    "UI_ACTION:batch:max", "UI_ACTION:material:steel", "UI_ACTION:batch:max", "UI_ACTION:"+action])
                self.assertEqual(frames[1]["selected_type"], "weapon")
                self.assertEqual(set(frames[1]["recipes"]), {AXE, SWORD})
                self.assertEqual(frames[3]["recipes"][AXE]["batches"], 3)
                self.assertFalse(frames[4]["recipes"][AXE]["ready"])
                quote = frames[5]["recipes"][AXE]
                self.assertTrue(quote["ready"])
                self.assertEqual(quote["consumed"], {"core:steel_billet":4, "core:wood":2, "core:plant_cordage":2})
                self.assertEqual(commands, [CraftCommand(self.sim.player_id, AXE, "steel", 2)])
                self.assertEqual((self.inv.count(AXE), self.inv.count("core:copper_ingot")), (2, 6))
                self.assertEqual([a.material for a in self.sim.state.artifacts.values()], ["core:steel"] * 2)

    def test_station_tabs_exclude_unknown_recipes_and_other_benches(self):
        self.setUp(legacy=False)
        before = deepcopy(self.sim.state.to_dict()), dict(self.inv.items)
        frames, commands = self.browse("workshops", ["UI_ACTION:type:tool", "UI_ACTION:workshop_ready",
                                                    "UI_ACTION:type:weapon", "UI_ACTION:batch:max"])
        self.assertEqual(dict((k,n) for k,_,n in frames[0]["types"]),
                         {"all": 5, "weapon": 2, "tool": 1, "armor": 1, "material": 1})
        self.assertEqual(set(frames[1]["recipes"]), {"core:craft_claw_hammer"})
        self.assertEqual(frames[2]["recipes"], {})
        self.assertEqual(frames[3]["recipes"], {})
        self.assertEqual(self.quote()["max_batches"], 0)
        ok, why, _ = self.sim.crafting.craft(AXE, self.inv, {FORGE}, preference="steel")
        self.assertFalse(ok)
        self.assertIn("anvil", why)
        self.assertFalse(commands)
        self.assertEqual((self.sim.state.to_dict(), self.inv.items), before)

    def test_max_obeys_process_cap_knowledge_and_station_access(self):
        self.inv.add("core:hide", 3)
        self.assertEqual(self.quote(SWORD, "steel")["max_batches"], 1)
        self.sim.state.player_knowledge.clear()
        self.assertEqual(self.quote(SWORD, "steel")["max_batches"], 0)
        self.sim.state.player_knowledge.append("tech:smelting")
        stations.InteriorWorkstationUITests.reserve(self, self.sim, self.plan, self.forge)
        quote = self.quote(tier="bronze")
        self.assertEqual(quote["max_batches"], 0)
        self.assertTrue(all(c["max_batches"] == 0 for c in quote["material_choices"]))

    def test_max_reserves_a_shared_catalyst_once_and_never_exceeds_cap(self):
        original = self.registry.recipes[AXE]
        self.addCleanup(self.registry.recipes.__setitem__, AXE, original)
        self.registry.recipes[AXE] = replace(original, catalysts={"core:copper_ingot": 1})
        self.assertEqual(self.quote(tier="copper")["max_batches"], 2)
        for iid in ("core:copper_ingot", "core:wood", "core:plant_cordage"):
            self.inv.add(iid, 100)
        self.assertEqual(self.quote(tier="copper")["max_batches"], MAX_BATCHES)

    def test_paid_orders_keep_their_name_and_finish(self):
        ok, message, _ = self.sim.crafting.craft(AXE, self.inv, {FORGE}, preference="bronze",
                                                 reserve_minutes=30, batches=2)
        self.assertTrue(ok, message)
        self.assertIn("Unfinished Bronze Greataxe", message)
        (_, carried), = unfinished.pack(self.registry, self.inv)
        quote = self.quote()
        self.assertEqual((carried["finish"], carried["name"]), ("core:bronze", quote["name"]))
        self.assertEqual(quote["outputs"][0]["material"], "core:bronze")
        self.assertEqual(quote["max_batches"], 0)

    def test_terminal_material_selection_limits_batches_and_requires_review(self):
        keys = iter(["END", "\r", "END", "\r", "END", "\r"])
        frames = []
        term = SimpleNamespace(size=lambda: (52, 16), read_key=lambda: next(keys), present=frames.append)
        result = terminal_order(term, NavigationStack(RouteState("recipes", "Recipes")),
            self.registry.recipes[AXE], "Forge", self.inv, self.registry, lambda n: self.quote(count=n))
        self.assertEqual(result, (2, "steel"))
        self.assertTrue(any("Max" in frame for frame in frames))
        self.assertEqual(self.inv.count("core:steel_billet"), 4)
