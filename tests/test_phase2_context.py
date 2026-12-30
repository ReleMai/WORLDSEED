"""Phase 2 right-click survival actions and read-only menu traversal."""
from copy import deepcopy
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.test_auto_pickup import FakeSim
from tests.test_homestead_safety import prepared_engine
from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.systems.state import pos_key
from worldseed.ui.auto_pickup import walk_to_visible_target


class ApproachTests(TestCase):
    def test_equal_path_prefers_local_region_but_can_cross_if_blocked(self):
        for blocked in (False, True):
            sim = FakeSim()
            if blocked:
                sim.visible_tiles_set.remove(pos_key(0, 1, 0))
            self.assertEqual(walk_to_visible_target(sim, 1, WorldPos(-1, 1, 0)), (1, ''))
            self.assertEqual(sim.player_pos, WorldPos(-1, 0, 0) if blocked else WorldPos(0, 1, 0))

    def test_harvest_reports_latest_event_after_150_messages(self):
        sim = SimpleNamespace(log=[SimpleNamespace(message='old')] * 150, player_pos=WorldPos(0, 0, 0))

        def gather(command):
            sim.log.pop(0)
            sim.log.append(SimpleNamespace(message='You need an axe.'))

        sim.execute = gather
        ctx = SimpleNamespace(sim=sim, player_id=1)
        self.assertEqual(app._gather_positions(ctx, [sim.player_pos]), 'You need an axe.')

    def test_new_combat_notice_does_not_hide_the_action_result(self):
        sim = SimpleNamespace(log=[SimpleNamespace(message='old')])

        def execute(command):
            sim.log.extend([SimpleNamespace(message='No catch.'), SimpleNamespace(message='Combat paused.')])

        sim.execute = execute
        self.assertEqual(app._survival_feedback(sim, object()), 'No catch. | Combat paused.')


class EntryPermissionTests(TestCase):
    def test_unlocked_entrance_warns_before_trespass_and_rechecks_guest_access(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        registry = ContentRegistry.load(DATA_DIR)
        fixture = build_fixture('village_street', registry, Path(directory), width=640, height=480, zoom=28)
        self.addCleanup(fixture.close)
        sim = fixture.sim
        ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id, registry=registry)
        door = next(row for row in sim.state.door_security.values() if row.role == 'entrance'
                    and sim.settlement_physicalization.frontage_for(row.property_id) == sim.player_pos)
        door.locked = False
        door.access = 'private'
        for part, key in (('body', 'enter_via_door'), ('door', 'enter_interior')):
            with self.subTest(part=part):
                before = deepcopy(sim.state.to_dict())
                with patch.object(app, '_select', return_value=None) as menu:
                    app._building_context_menu(ctx, _fake_term([]), door.property_id, part)
                self.assertIn('trespassing', dict(menu.call_args.args[2])[key])
                self.assertEqual(before, sim.state.to_dict())
        door.guest_access_until['player'] = sim.state.clock_minute + 1

        def expire_invitation(term, title, rows, **kwargs):
            self.assertNotIn('trespassing', dict(rows)['enter_via_door'])
            door.guest_access_until.clear()
            return 'enter_via_door'

        with patch.object(app, '_select', side_effect=expire_invitation):
            message = app._building_context_menu(ctx, _fake_term([]), door.property_id, 'body')
        self.assertIn('permission changed', message)
        self.assertIsNone(sim.interiors.player_presence())
        self.assertFalse(sim.state.player_trespass_property_id)


class WaterContextTests(TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        sim = self.sim
        self.ctx = SimpleNamespace(sim=sim, player_id=sim.player_id, entities=sim.entities,
                                   registry=sim.registry, world=sim.world)
        self.inv = sim.entities.get(sim.player_id, Inventory)
        self.inv.items.clear()
        self.target = sim.player_pos.moved(1, 0)
        sim.world.set_terrain(self.target, 'core:river_shallow')
        sim.visible_tiles_set.update(pos_key(x, 9, 0) for x in range(9, 13))

    def test_escape_returns_from_bait_to_method_to_world_without_generation(self):
        self.inv.add('core:reed_rod', 1)
        self.inv.add('core:fiber_line', 1)
        self.sim.combat.ready_weapon('core:reed_rod', self.inv)
        term = _fake_term(['3', '2', 'ESC', 'ESC', 'ESC'])
        before = deepcopy(self.sim.state.to_dict())
        with patch.object(self.sim.world.generator, 'terrain_at', side_effect=AssertionError('generation')):
            self.assertEqual(app._world_context_menu(self.ctx, term, self.target), app.UI_BACK)
        self.assertEqual([next(title for title in ('WORLD ACTIONS', 'FISHING METHOD', 'BAIT / LURE')
                               if title in frame) for frame in term.frames],
                         ['WORLD ACTIONS', 'FISHING METHOD', 'BAIT / LURE', 'FISHING METHOD', 'WORLD ACTIONS'])
        self.assertEqual(before, self.sim.state.to_dict())

    def test_empty_pack_hand_cast_executes_once(self):
        term = _fake_term(['3', '1'])
        before = self.sim.clock.minute
        with patch.object(self.sim, '_ensure_nearby_world'):
            app._world_context_menu(self.ctx, term, self.target)
        self.assertEqual(self.sim.state.fishing_attempts, 1)
        self.assertIn('bare hands', term.frames[-1])
        self.assertIn(f'{self.sim.clock.minute-before} min', term.frames[-1])
        self.assertFalse(any('bait' in entry.message.lower() for entry in self.sim.log))

    def test_fishing_hub_returns_to_water_picker_on_escape(self):
        sim = self.sim
        sim.world.set_terrain(sim.player_pos.moved(0, 1), 'core:lake_shallow')
        sim.visible_tiles_set.add(pos_key(9, 10, 0))
        term = _fake_term(['2', 'ESC', 'ESC'])
        before = deepcopy(sim.state.to_dict())
        self.assertEqual(app._fishing_action(self.ctx, term), app.UI_BACK)
        self.assertIn('CHOOSE FISHING WATER', term.frames[0])
        self.assertIn('FISHING METHOD', term.frames[1])
        self.assertIn('CHOOSE FISHING WATER', term.frames[-1])
        self.assertEqual(before, sim.state.to_dict())

    def test_visible_distant_source_walks_then_requests_confirmation(self):
        sim = self.sim
        sim.world.set_terrain(self.target, 'core:grass')
        target = sim.player_pos.moved(3, 0)
        sim.world.set_terrain(target, 'core:river_shallow')
        vitals = sim.entities.get(sim.player_id, Vitals)
        vitals.thirst = 60
        term = _fake_term(['1', 'ESC'])
        with patch.object(sim, '_ensure_nearby_world'):
            app._world_context_menu(self.ctx, term, target)
        self.assertEqual(sim.player_pos, target.moved(-1, 0))
        self.assertIn('Walk to freshwater', term.frames[0])
        self.assertIn('illness risk', term.frames[-1])
        self.assertGreaterEqual(vitals.thirst, 60)
        with patch.object(sim, '_ensure_nearby_world'):
            app._world_context_menu(self.ctx, _fake_term(['1']), target)
        self.assertLess(vitals.thirst, 60)

    def test_hidden_water_stays_out_of_world_and_fishing_menus(self):
        sim = self.sim
        sim.visible_tiles_set.remove(pos_key(self.target.x, self.target.y, 0))
        term = _fake_term([])
        self.assertEqual(app._world_context_menu(self.ctx, term, self.target), app.UI_BACK)
        self.assertIn('No visible', app._fishing_action(self.ctx, term))
        self.assertFalse(term.frames)
        self.assertEqual(sim.state.fishing_attempts, 0)

    def test_lost_sight_during_selection_cancels_the_cast(self):
        sim = self.sim

        def lose_sight(*args, **kwargs):
            sim.visible_tiles_set.discard(pos_key(self.target.x, self.target.y, 0))
            return 'hand'

        with patch.object(app, '_select', side_effect=lose_sight):
            self.assertIn('changed', app._fishing_action(self.ctx, _fake_term([]), self.target))
        self.assertEqual(sim.state.fishing_attempts, 0)

    def test_deep_saltwater_shows_warning_and_gear_without_walking_or_drinking(self):
        sim = self.sim
        target = sim.player_pos.moved(3, 0)
        sim.world.set_terrain(target, 'core:ocean_deep')
        term = _fake_term(['ESC'])
        before = deepcopy(sim.state.to_dict())
        self.assertEqual(app._world_context_menu(self.ctx, term, target), app.UI_BACK)
        self.assertIn('Salt or brackish', term.frames[0])
        self.assertIn('rod and line', term.frames[0])
        self.assertNotIn('Drink', term.frames[0])
        self.assertNotIn('Walk to', term.frames[0])
        self.assertEqual(before, sim.state.to_dict())

    def test_bait_hint_matches_affinity_score_and_only_appears_for_usable_methods(self):
        sim = self.sim
        self.inv.add('core:reed_rod', 1)
        self.inv.add('core:fiber_line', 1)
        self.sim.combat.ready_weapon('core:reed_rod', self.inv)
        fish = next(f for f in sim.registry.fish.values() if f.bait_affinity)
        bonus = max(fish.bait_affinity.values()) // 2
        with patch.object(sim.fishing, '_weighted_fish', return_value=fish), \
                patch('worldseed.systems.fishing.PCG32') as rng:
            rng.return_value.randbelow.return_value = 99
            for method in ('hand', 'rod'):
                _, message, _, _ = sim.fishing.attempt(self.target, self.inv, method, '', 1, 0, 0, 0)
                self.assertIn('No catch', message)
                if method == 'hand':
                    self.assertNotIn('bait', message)
                else:
                    self.assertIn(f'{bonus} points', message)
