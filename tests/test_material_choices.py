"""Batch comparisons must explain actual commands, including whole-piece rounding."""
from copy import deepcopy
from dataclasses import replace
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

from tests import test_interior_workstation_ui as stations
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.sim.commands import CraftCommand
from worldseed.sim.engine import Simulation
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.ui.crafting_browser import _first_blocker
from worldseed.ui.material_choices import terminal_material_rows, terminal_material_detail
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.recipe_orders import RecipeOrder
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.terminal_crafting import terminal_order


class MaterialChoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def fixture(self):
        stock = {'core:stone_flake': 2, 'core:tool_handles': 2,
                 'core:hardwood_blank': 2, 'core:plant_cordage': 2}
        sim, _, _, inv, _ = stations.InteriorWorkstationUITests.fixture(self, inputs=stock)
        sim.crafting.artifact_system = ArtifactSystem(sim.state, self.registry, b'material-order')
        sim.state.player_discovered_recipes = ['core:stone_knife']
        return sim, inv

    def quote(self, sim, inv, preference='refined', batches=2):
        recipe = self.registry.recipes['core:stone_knife']
        data = app._recipe_ui_data(self.registry, sim, inv, [recipe], material_preference=preference,
                                   order=RecipeOrder(recipe.id, batches))
        return data['recipes'][recipe.id]

    def test_two_knife_choices_match_time_whole_items_and_actual_grades(self):
        for preference in ('auto', 'refined', 'recovered'):
            with self.subTest(preference=preference):
                sim, inv = self.fixture()
                before = deepcopy(sim.state.to_dict()), dict(inv.items)
                quote = self.quote(sim, inv, preference)
                choices = quote['material_choices']
                self.assertEqual([row['preferences'] for row in choices], [['auto', 'refined'], ['recovered']])
                current = next(row for row in choices if preference in row['preferences'])
                self.assertEqual(current['outputs'][0]['quality'], quote['outputs'][0]['quality'])
                self.assertEqual(len(current['changed']), 1)
                piece = current['changed'][0]
                expected = ('core:tool_handles', 2, 4, 4) if preference == 'recovered' else ('core:hardwood_blank', 1, 4, 10)
                self.assertEqual((piece['id'], piece['qty'], piece['used'], piece['capacity']), expected)
                self.assertEqual((sim.state.to_dict(), inv.items), before)
                duration = Simulation._craft(sim, CraftCommand(sim.player_id, 'core:stone_knife', preference, 2))
                self.assertEqual(duration, quote['minutes'])
                self.assertEqual(inv.count('core:stone_knife'), 2)
                self.assertEqual(inv.count('core:tool_handles'), 0 if preference == 'recovered' else 2)
                for spent in current['pieces']:
                    self.assertEqual(inv.count(spent['id']), spent['left'])
                artifacts = list(sim.state.artifacts.values())
                self.assertEqual([a.quality for a in artifacts], [current['outputs'][0]['quality']] * 2)
                self.assertEqual(artifacts[0].components['crafting']['ingredients'], quote['consumed_items'])

    def test_terminal_reports_differences_and_fallback_without_unknown_alternatives(self):
        sim, inv = self.fixture()
        quote = self.quote(sim, inv)
        options = terminal_material_rows(quote)
        self.assertEqual([key for key, _ in options], ['auto', 'recovered'])
        self.assertIn('Hardwood Blank ×1 · 4/10 units', options[0][1])
        self.assertIn('Tool Handles ×2 · 4/4 units', options[1][1])
        self.assertNotIn('Planed Board', str(options))
        del inv.items['core:hardwood_blank']
        quote = self.quote(sim, inv)
        self.assertEqual(len(quote['material_choices']), 1)
        details = terminal_material_detail(quote, 'refined')
        self.assertTrue(any('Fallback' in line and 'Tool Handles' in line for line in details))
        self.assertNotIn('Hardwood Blank', str(details))

    def test_short_order_has_no_invented_costs_and_names_its_blocker(self):
        sim, inv = self.fixture()
        inv.items['core:stone_flake'] = 1
        quote = self.quote(sim, inv)
        self.assertFalse(quote['ready'])
        self.assertFalse(quote['material_choices'])
        self.assertIn('sharp edge', _first_blocker(quote))
        self.assertIn('1 more', _first_blocker(quote))
        before = dict(inv.items)
        Simulation._craft(sim, CraftCommand(sim.player_id, 'core:stone_knife', 'refined', 2))
        self.assertEqual(inv.items, before)

    def test_narrow_review_pages_all_costs_and_restores_choice_on_back(self):
        sim, inv = self.fixture()
        parent = RouteState('recipes', 'Recipes', selected=7, scroll=4)
        nav = NavigationStack(parent)
        frames = []
        events = iter(['DOWN', '\r', 'DOWN', '\r', 'END', 'ESC', '\r', 'END', '\r'])
        term = SimpleNamespace(size=lambda: (40, 12), read_key=lambda: next(events), present=frames.append)
        recipe = self.registry.recipes['core:stone_knife']
        before = deepcopy(sim.state.to_dict()), dict(inv.items)
        result = terminal_order(term, nav, recipe, 'Craft', inv, self.registry,
                                lambda n: self.quote(sim, inv, 'auto', n))
        self.assertEqual(result, (2, 'recovered'))
        self.assertEqual((nav.depth, nav.current.selected, nav.current.scroll), (1, 7, 4))
        self.assertEqual((sim.state.to_dict(), inv.items), before)
        self.assertIn('Keep Hardwood Blank ×2', '\n'.join(frames))
        self.assertIn('Trade value', frames[-1])
        for frame in frames:
            self.assertLessEqual(len(frame.splitlines()), 12)
            self.assertLessEqual(max(map(len, frame.splitlines())), 40)

    @unittest.skipUnless(PygameTerminal.available(), 'requires pygame-ce')
    def test_minimum_panel_click_and_keyboard_select_the_same_recovered_order(self):
        term = PygameTerminal(800, 550)
        term.enter()
        self.addCleanup(term.restore)
        term._floating_panels['crafting'] = dict(x=10, y=10, w=740, h=500)
        for keys in (('+', 'm', 'm', 'c', 'ESC'), ('+', 'click', 'c', 'ESC')):
            sim, inv = self.fixture()
            commands = []
            def execute(cmd):
                commands.append(cmd)
                Simulation._craft(sim, cmd)
            sim.execute = execute
            events = iter(keys)
            def read():
                key = next(events)
                if key != 'click':
                    return key
                target = next(rect for rect, token in term._pointer_targets
                              if token == 'UI_ACTION:material:recovered')
                self.assertTrue(term._panel_detail_view[1].contains(target))
                self.assertGreaterEqual(target.height, 17)
                return term._hit_token(target.center)
            term.read_key = read
            ctx = SimpleNamespace(sim=sim, registry=self.registry, entities=sim.entities, player_id=sim.player_id)
            app._crafting_menu_graphical(ctx, term)
            self.assertEqual(commands, [CraftCommand(sim.player_id, 'core:stone_knife', 'recovered', 2)])
            self.assertEqual(inv.count('core:hardwood_blank'), 2)
            self.assertEqual(inv.count('core:tool_handles'), 0)

    def test_retained_catalyst_reserved_once_across_two_batches(self):
        sim, inv = self.fixture()
        recipe = self.registry.recipes['core:stone_knife']
        self.addCleanup(self.registry.recipes.__setitem__, recipe.id, recipe)
        self.registry.recipes[recipe.id] = replace(recipe, catalysts={'core:hardwood_blank': 1})
        quote = self.quote(sim, inv)
        self.assertTrue(quote['ready'])
        self.assertIn('Retain Hardwood Blank (catalyst) ×1', terminal_material_detail(quote, 'refined'))
        self.assertEqual(quote['consumed']['core:hardwood_blank'], 1)
        Simulation._craft(sim, CraftCommand(sim.player_id, recipe.id, 'refined', 2))
        self.assertEqual(inv.count('core:hardwood_blank'), 1)
        self.assertEqual(inv.count('core:stone_knife'), 2)
