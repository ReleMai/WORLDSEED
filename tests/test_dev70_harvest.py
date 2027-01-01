"""A visible resource's quote and its committed gather use the same yield."""
from copy import deepcopy
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import GatherCommand
from worldseed.systems.resources import FeatureView
from worldseed.systems.state import pos_key
from worldseed.ui.world_actions import harvest_action


class HarvestPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        fixture = build_fixture('camp', self.registry, Path(folder), width=640, height=480, zoom=28)
        self.addCleanup(fixture.close)
        self.sim = sim = fixture.sim
        self.ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id,
                                   registry=self.registry)
        self.inv = sim.entities.get(sim.player_id, Inventory)
        self.inv.items.clear()
        self.target = sim.player_pos.moved(1, 0)
        self.features = {self.target: 'core:pine_tree'}
        sim.resources._base_feature = lambda p, minute=None, *, collision_only=False: self.features.get(p)
        sim.resources.prepared_feature_at = sim.resources.feature_at

    def test_context_quotes_actual_axe_work_and_all_products_without_mutation(self):
        sim, target = self.sim, self.target
        self.inv.add('core:felling_axe', 1)
        sim.state.player_held_tool = "core:felling_axe"
        sim.entities.get(sim.player_id, Vitals).stamina = 15
        sim.state.player_skills['woodcutting'] = 5
        sim.state.player_talents = ['woodsman']
        start = sim.clock.minute
        before = deepcopy(sim.state.to_dict()), dict(self.inv.items), sim.resources.revision
        with patch.object(app, '_select', return_value=None) as popup:
            app._world_context_menu(self.ctx, _fake_term([]), target)
        row = dict(popup.call_args.args[2])['gather']
        materials = popup.call_args.kwargs['subtitle']
        self.assertIn('axe', row)
        self.assertEqual(before, (sim.state.to_dict(), self.inv.items, sim.resources.revision))
        sim.execute(GatherCommand(sim.player_id, 1, 0))
        self.assertIn(f'{sim.clock.minute-start} min', row)
        for iid in ('core:wood', 'core:bark', 'core:pine_bough'):
            self.assertGreater(self.inv.count(iid), 0)
            self.assertIn(f'{self.registry.items[iid].name} ×{self.inv.count(iid)}', materials)
        self.assertIsNone(harvest_action(self.ctx, target, 1))

    def test_gather_delivers_clay_only_after_progress_returns(self):
        self.features[self.target]='core:clay_bank'
        sim=self.sim
        samples=[]
        receipts=[]
        sim._gathered_callback=lambda cmd,items: receipts.append((self.inv.items.copy(),items))
        def timer(command,minutes,advance):
            samples.append(self.inv.count('core:clay_lump'))
            advance(minutes-1)
            samples.append(self.inv.count('core:clay_lump'))
            advance(1)
            self.assertEqual(receipts, [])
        sim._action_progress_callback=timer
        sim.execute(GatherCommand(1,1,0))
        self.assertEqual(samples,[0,0])
        self.assertGreater(self.inv.count('core:clay_lump'),0)
        (delivered, events), = receipts
        self.assertEqual(delivered, self.inv.items)
        self.assertEqual({e.item_id:e.amount for e in events}, delivered)

    def test_instant_collection_reports_every_stack_once_and_rejects_stale_clicks(self):
        sim = self.sim
        receipts, gestures = [], []
        sim._instant_action_callback = lambda _, cmd: gestures.append(cmd)
        sim._gathered_callback = lambda cmd, items: receipts.append(items)
        sim.execute(GatherCommand(1, 1, 0))  # No axe.
        self.assertEqual(receipts, [])
        self.features[self.target] = 'core:reed_bed'
        start = sim.clock.minute
        sim.execute(GatherCommand(1, 1, 0))
        sim.execute(GatherCommand(1, 1, 0))
        self.assertEqual(sim.clock.minute, start)
        events, = receipts
        self.assertEqual(gestures,[GatherCommand(1,1,0)])
        self.assertTrue(events)
        self.assertEqual({e.item_id:e.amount for e in events}, self.inv.items)

    def test_ore_left_in_a_boulder_is_not_reported_as_received(self):
        from worldseed.sim.engine import TickResult
        sim = self.sim
        result = TickResult()
        with patch('worldseed.sim.engine.hash_u64', return_value=0), \
                patch('worldseed.sim.engine.hauling.bulky_yield', return_value=True) as bulky:
            sim._deliver_gather(GatherCommand(1,1,0), WorldPos(7,4,-1), {'core:iron_ore':5}, result)
        self.assertEqual(bulky.call_args.args[3], 4)
        self.assertEqual(self.inv.count('core:iron_ore'), 1)
        event, = result.events
        self.assertEqual((event.item_id,event.amount), ('core:iron_ore',1))

    def test_reeds_show_optional_cutter_bonus_and_remain_instant(self):
        self.features[self.target] = 'core:reed_bed'
        sim, target = self.sim, self.target
        feature = sim.resources.prepared_feature_at(target)
        hand = sim.resources.harvest_preview(target, self.inv, feature)
        self.assertIn('by hand', harvest_action(self.ctx, target, 1).label)
        self.inv.add('core:stone_knife', 1)
        sim.state.player_readied_weapon = "core:stone_knife"
        start = sim.clock.minute
        quote = harvest_action(self.ctx, target, 1)
        self.assertIn('instant', quote.label)
        self.assertIn('cutter', quote.label)
        sim.execute(GatherCommand(sim.player_id, 1, 0))
        count = self.inv.count('core:reed_bundle')
        self.assertIn(f'×{count}', quote.materials)
        self.assertGreater(count, hand[3]['core:reed_bundle'])
        sim.execute(GatherCommand(sim.player_id, 1, 0))
        self.assertEqual(self.inv.count('core:reed_bundle'), count)
        self.assertEqual(start, sim.clock.minute)

    def test_absent_hidden_and_unprepared_targets_do_not_generate_or_reveal(self):
        sim, target = self.sim, self.target
        key = pos_key(target.x, target.y, target.z)
        with patch.object(sim.world, 'tile_at', side_effect=AssertionError('terrain lookup')), \
             patch.object(sim.resources, 'feature_at', side_effect=AssertionError('generation')), \
             patch.object(sim.resources, 'prepared_feature_at', return_value=None) as read:
            self.assertIsNone(harvest_action(self.ctx, target, 1))
            read.return_value = FeatureView('core:pine_tree')
            self.assertIn('needs axe', harvest_action(self.ctx, target, 1).label)
            sim.visible_tiles_set.remove(key)
            read.reset_mock()
            self.assertIsNone(harvest_action(self.ctx, target, 1))
            read.assert_not_called()

    def test_cave_rock_preview_uses_prepared_wall_and_one_real_depletion(self):
        sim = self.sim
        target = WorldPos(self.target.x, self.target.y, -1)
        sim.visible_tiles_set.add(pos_key(target.x, target.y, target.z))
        terrain = next(t for t in self.registry.terrains.values()
                       if t.gather_item and t.gather_amount and t.depleted_to and 'ore' in t.tags)
        tile = SimpleNamespace(terrain=terrain)
        with patch.object(sim.world, 'prepared_tile_at', return_value=tile), \
             patch.object(sim.world, 'tile_at', side_effect=AssertionError('generation')):
            self.assertIn('pick', harvest_action(self.ctx, target, 1).blocked)
            self.inv.add('core:iron_pick', 1)
            self.sim.state.player_readied_weapon = "core:iron_pick"
            quote = harvest_action(self.ctx, target, 1)
        with patch.object(sim.world, 'tile_at', return_value=tile), \
             patch.object(sim.world, 'set_terrain') as deplete:
            sim.resources.harvest(target, self.inv, sim.clock.minute)
        deplete.assert_called_once_with(target, terrain.depleted_to)
        self.assertIn(f'×{self.inv.count(terrain.gather_item)}', quote.materials)

    def test_keyboard_and_narrow_context_share_preview(self):
        self.features[self.sim.player_pos] = 'core:nettle_patch'
        quote = harvest_action(self.ctx, self.sim.player_pos, 0)
        term = _fake_term(['ESC'], size=(44, 16))
        with patch.object(app, '_present_game_frame') as frame, \
             patch.object(self.sim.resources, 'is_harvestable', side_effect=AssertionError('generation')):
            app._gather_action(self.ctx, term)
        self.assertIn(quote.materials, frame.call_args.args[3])
        term = _fake_term(['ESC'], size=(44, 16))
        app._world_context_menu(self.ctx, term, self.sim.player_pos)
        self.assertIn(quote.materials, term.frames[-1])
        self.assertTrue(all(len(line) <= 44 for line in term.frames[-1].splitlines()))

    def test_one_blocked_keyboard_target_does_not_consume_time(self):
        before = self.sim.clock.minute
        with patch.object(self.sim, 'execute', side_effect=AssertionError('missing tool')):
            self.assertIn('axe', app._gather_action(self.ctx, _fake_term([])))
        self.assertEqual(before, self.sim.clock.minute)
