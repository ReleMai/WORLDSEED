"""Drive the real retained workbench from an empty pack to a paid first craft."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tests.test_ui_rc2 import _fake_term
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import CraftCommand, DiscoveryPotCommand, PickupCommand
from worldseed.systems.state import GroundPile, LivingWorldState, pos_key
from worldseed.ui.discovery import discovery_data, discovery_result
from worldseed.ui.pygame_terminal import PygameTerminal


class FirstCraftTests(unittest.TestCase):
    def setUp(self):
        sim, _ = prepared_engine(self)
        self.enterContext(patch.object(sim, '_ensure_nearby_world'))
        self.ctx = SimpleNamespace(sim=sim, entities=sim.entities, registry=sim.registry, player_id=sim.player_id)
        self.inv = sim.entities.get(sim.player_id, Inventory)
        self.inv.items.clear()
        sim.state.player_discovered_items.clear()
        sim.state.player_crafting_discovery_enabled = True
        pos = sim.player_pos
        sim.state.ground_piles[pos_key(pos.x, pos.y, pos.z)] = GroundPile(pos.x, pos.y, pos.z, {'core:stone': 5})
        sim.execute(PickupCommand(sim.player_id, item_id='core:stone'))
        self.assertIn('core:stone', sim.state.player_discovered_items)
        self.assertFalse(sim.state.player_discovered_recipes)

    def test_mouse_pickup_inspect_stage_unstage_mix_open_craft_and_return(self):
        if not PygameTerminal.available():
            self.skipTest('requires pygame-ce')
        self.enterContext(patch.dict(os.environ, {'SDL_VIDEODRIVER': 'dummy', 'SDL_AUDIODRIVER': 'dummy'}))
        term = PygameTerminal(820, 570)
        term.enter()
        self.addCleanup(term.restore)
        term._floating_panels['crafting'] = dict(x=16, y=16, w=740, h=500)
        pg = term.pg
        pg.event.clear()
        sim = self.ctx.sim
        before = deepcopy(sim.state.to_dict()), sim.clock.minute, self.inv.items.copy()
        actions = iter(['UI_CONTEXT:0', 'UI_SELECT:0', 'UI_ACTION:remove_slot:0', 'UI_SELECT:0',
                        'UI_ACTION:mix', 'UI_ACTION:view_recipe', 'UI_ACTION:craft', 'ESC', 'ESC'])
        read_key = term.read_key
        frames = []
        def click():
            token = next(actions)
            frames.append(term._current_presentation)
            rect = next(rect for rect, value in term._pointer_targets if value == token)
            if token == 'UI_ACTION:mix':
                self.assertEqual((sim.state.to_dict(), sim.clock.minute, self.inv.items), before)
            if token == 'UI_ACTION:view_recipe':
                self.assertEqual(self.inv.items, before[2])
                self.assertEqual(sim.state.player_unseen_recipes, ['core:craft_sift_crushed_stone','core:sling_stone','core:stone_flake'])
            if token == 'UI_ACTION:craft':
                self.assertEqual(sim.state.player_unseen_recipes, ['core:craft_sift_crushed_stone','core:sling_stone','core:stone_flake'])
            self.assertFalse(term._pump_realtime())
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=rect.center))
            return read_key()
        term.read_key = click
        term.set_realtime_callback(lambda: self.fail('clock advanced while browsing'))
        with patch.object(sim, 'execute', wraps=sim.execute) as calls:
            app._crafting_menu(self.ctx, term, 'discovery')
        self.assertEqual([c.args[0] for c in calls.call_args_list], [
            DiscoveryPotCommand(sim.player_id, ('core:stone',)), CraftCommand(sim.player_id, 'core:stone_flake')])
        self.assertEqual(self.inv.count('core:stone_flake'), 2)
        self.assertEqual(self.inv.count('core:stone'), 4)
        self.assertEqual(frames[-1], 'discovery_pot')
        restored = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertEqual(restored.player_crafting_log[-1]['recipe_id'], 'core:stone_flake')
        self.assertEqual(restored.player_unseen_recipes,['core:craft_sift_crushed_stone','core:sling_stone'])
        self.assertEqual(term._realtime_pause_depth, 0)

    def test_incompatible_filter_back_and_use_links_retain_staged_material(self):
        sim = self.ctx.sim
        sim.execute(DiscoveryPotCommand(sim.player_id, ('core:stone',)))
        before = deepcopy(sim.state.to_dict()), sim.clock.minute, self.inv.items.copy()
        frames = []
        keys = iter(['UI_ACTION:recipe_filter:missing','UI_ACTION:tab:discovery',
                     'UI_SELECT:0','v','ESC','u','ESC','UI_ACTION:tab:recipes','ESC'])
        def record(kind, title, rows, selected, **kwargs):
            data = kwargs['data']
            frames.append((kind, data['selected_key'], data.get('recipe_filter'),
                           data.get('selected_items'), set(data.get('recipes', {}))))
        term = SimpleNamespace(mouse_ui=True, read_key=lambda:next(keys), size=lambda:(80,24),
                               menu_page_size=lambda name:1, present_feature_menu=record)
        app._crafting_menu(self.ctx,term)
        self.assertEqual(frames[1][1], 'core:craft_sift_crushed_stone')
        self.assertNotIn('core:stone_flake',frames[1][-1])
        self.assertEqual(frames[4][1:3], ('core:stone_flake','all'))
        self.assertEqual(frames[5], frames[3])
        self.assertEqual(frames[6][-1],set(sim.state.player_discovered_recipes))
        self.assertEqual(frames[7], frames[3])
        self.assertEqual(frames[8], frames[1])
        self.assertEqual((sim.state.to_dict(), sim.clock.minute, self.inv.items), before)

    def test_catalyst_uses_require_knowledge_and_clue_rollover_is_visible(self):
        sim = self.ctx.sim
        recipe = next(r for r in sim.registry.recipes.values() if r.name == 'Fine Sifted Flour')
        iid = next(iter(recipe.catalysts))
        self.inv.add(iid, 1)
        def uses():
            projection = discovery_data(sim, sim.registry, self.inv, (), set(), '')
            return projection['items'].get(iid, {}).get('learned_ids', [])
        self.assertNotIn(recipe.id, uses())
        sim.state.player_discovered_recipes.append(recipe.id)
        self.assertIn(recipe.id, uses())
        state = sim.state
        state.player_crafting_hints = [dict(recipe_id=str(i), station_id='core:campfire') for i in range(200)]
        old = state.player_crafting_hints[-1]
        state.player_crafting_hints.pop(0)
        state.player_crafting_hints.append(dict(recipe_id='core:soap', station_id='core:campfire'))
        learned, clue = discovery_result(state, {recipe.id}, old, sim.registry)
        self.assertFalse(learned)
        self.assertIn('Samples kept',clue)
        self.assertNotIn('Soap',clue)

    def test_terminal_staging_does_not_commit_until_selected(self):
        # Home, sample, stage, mix, View recipe, one batch, review, then return.
        term = _fake_term(['4','\r','\r','HOME','\r','\r','\r','\r','ESC','ESC'],size=(42,14))
        sim = self.ctx.sim
        with patch.object(sim,'execute',wraps=sim.execute) as commands:
            app._crafting_menu(self.ctx,term)
        self.assertEqual([type(c.args[0]) for c in commands.call_args_list], [DiscoveryPotCommand,CraftCommand])
        self.assertIn('Idea recorded, samples kept', '\n'.join(term.frames))
        self.assertEqual(self.inv.count('core:stone_flake'),2)
        self.assertFalse(term.keys)
        for frame in term.frames:
            self.assertLessEqual(len(frame.splitlines()),14,frame)
            self.assertLessEqual(max(map(len,frame.splitlines())),42,frame)
