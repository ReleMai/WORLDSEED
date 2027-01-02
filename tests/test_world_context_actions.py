"""Right-click selection, approach and game-command authority."""
from dataclasses import replace
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_homestead_access_ui as cabin
from tests import test_interior_engine as indoor
from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.gpu_buildings import resource_at_pointer
from worldseed.systems.homestead_blueprints import doorway
from worldseed.systems.interior_state import InteriorPile, InteriorRect
from worldseed.systems.resources import FeatureView
from worldseed.systems.state import CropPlot, GroundPile, pos_key
from worldseed.systems.water_access import WaterAccess


class ContextActionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        fixture = build_fixture('camp', self.registry, Path(directory), width=640, height=480, zoom=28)
        self.addCleanup(fixture.close)
        self.sim = sim = fixture.sim
        self.origin = sim.player_pos
        self.ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id,
                                   registry=sim.registry)
        self.inv = sim.entities.get(sim.player_id, Inventory)

    def choose(self, target, choice):
        with patch.object(app, '_select', return_value=choice) as menu:
            message = app._world_context_menu(self.ctx, _fake_term([]), target)
        rows = dict(menu.call_args.args[2])
        if choice:
            self.assertIn(choice, rows)
        return message, rows

    def test_outdoor_smithing_uses_the_exact_fixture_or_built_forge(self):
        from worldseed.systems import smithing
        from worldseed.systems.physicalization import PhysicalizedSettlementCell
        from worldseed.systems.state import StructureInstance
        target = self.origin.moved(1, 0)
        x, y, z = target.x, target.y, target.z
        key = pos_key(x,y,z)
        self.sim.visible_tiles_set.add(key)
        cells = self.sim.settlement_physicalization._cells
        for piece in smithing.STATIONS:
            for layer in ('fixture', 'structure'):
                with self.subTest(piece=piece, layer=layer):
                    attrs = {layer+'_piece_id':piece, layer+'_piece_uid':'station:7'}
                    cells[x,y] = PhysicalizedSettlementCell(x,y,'town',**attrs)
                    with patch('worldseed.ui.smithing.play', return_value='opened') as play:
                        message, rows = self.choose(target, 'use_fixture')
                        self.assertEqual(message, 'opened')
                        self.assertEqual(rows['use_fixture'], 'Use '+self.registry.settlement_pieces[piece].name.lower())
                        self.assertNotIn('use_forge', rows)
                        play.assert_called_once_with(self.ctx, unittest.mock.ANY, 'station:7')
        del cells[x,y]
        self.sim.state.structures[key] = StructureInstance('core:forge',x,y,z)
        with patch('worldseed.ui.smithing.play', return_value='opened') as play:
            message, rows = self.choose(target, 'use_forge')
            self.assertEqual(message, 'opened')
            self.assertEqual(rows['use_forge'], 'Use forge')
            self.assertNotIn('use_fixture', rows)
            play.assert_called_once_with(self.ctx, unittest.mock.ANY, f'core:forge:{x}:{y}:{z}')

    def test_board_opens_once_and_rechecks_presence_after_menu(self):
        target = self.origin.moved(1, 0)
        sim = self.sim
        sim.visible_tiles_set.add(pos_key(target.x,target.y,target.z))
        before = sim.state.to_dict()
        settlement = SimpleNamespace(uid='town')
        with patch.object(type(sim.settlement_physicalization), 'board_at', return_value='town') as board, \
             patch('worldseed.systems.commission_offers.board_location', return_value=(settlement,target,1)), \
             patch('worldseed.ui.quest_board.choose_quest', return_value=None) as choose, \
             patch.object(app, '_select', side_effect=['town_board',None,'town_board']):
            app._world_context_menu(self.ctx, _fake_term([]), target)
            choose.assert_called_once()
            board.side_effect = ['town',None]
            result = app._world_context_menu(self.ctx, _fake_term([]), target)
            self.assertIn('visible board', result)
            choose.assert_called_once()
        self.assertEqual(sim.state.to_dict(), before)

    def test_tree_requires_axe_before_walking_and_uses_timed_gather_once(self):
        sim = self.sim
        target = self.origin.moved(2, 0)
        sim.resources._base_feature = lambda p, minute=None, *, collision_only=False: 'core:oak_tree' if p == target else None
        sim.resources.prepared_feature_at = sim.resources.feature_at
        before = sim.state.to_dict()
        start = sim.clock.minute
        message, rows = self.choose(target, 'gather')
        self.assertIn('Chop down', rows['gather'])
        self.assertIn('axe', message)
        self.assertEqual(sim.state.to_dict(), before)
        self.assertEqual(sim.player_pos, self.origin)
        self.inv.add('core:stone_axe', 1)
        self.assertIn('axe', self.choose(target, 'gather')[0])
        self.assertEqual(sim.player_pos, self.origin)
        sim.state.player_readied_weapon = 'core:stone_axe'
        logs = self.inv.count('core:wood')
        _, rows = self.choose(target, 'gather')
        self.assertIn('Walk', rows['gather'])
        self.assertEqual(sim.player_pos, self.origin.moved(1, 0))
        self.assertGreater(sim.clock.minute, start)
        self.assertGreater(self.inv.count('core:wood'), logs)
        self.assertIn(pos_key(target.x, target.y, 0), sim.state.resource_depletion)
        self.assertNotIn('gather', self.choose(target, None)[1])

    def test_field_gather_menu_respects_pick_and_loot(self):
        sim = self.sim
        target = self.origin.moved(1, 0)
        sim.resources.prepared_feature_at = sim.resources.feature_at
        for fid in ('core:surface_boulder', 'core:blueberry_bush', 'core:loose_stone'):
            with self.subTest(feature=fid):
                key = pos_key(target.x, target.y, target.z)
                sim.state.resource_depletion.pop(key, None)
                sim.resources._base_feature = lambda p, *args, **kw: fid if p == target else None
                start = sim.clock.minute
                if fid == 'core:surface_boulder':
                    self.assertIn('pick', self.choose(target, 'gather')[0].lower())
                    self.assertNotIn(key, sim.state.resource_depletion)
                    self.inv.add('core:stone_pick', 1)
                    self.assertIn('pick', self.choose(target, 'gather')[0].lower())
                    sim.state.player_readied_weapon = 'core:stone_pick'
                _, _, minutes, loot = sim.resources.harvest_preview(target, self.inv, FeatureView(fid))
                before = {item: self.inv.count(item) for item in loot}
                self.choose(target, 'gather')
                self.assertEqual(sim.clock.minute - start, minutes)
                for item, amount in loot.items():
                    self.assertEqual(self.inv.count(item), before[item] + amount)
                self.assertNotIn('gather', self.choose(target, None)[1])

    def test_every_ripe_crop_uses_existing_harvest_once(self):
        target = self.origin
        key = pos_key(target.x,target.y,target.z)
        for fid,crop in self.registry.crops.items():
            with self.subTest(crop=fid):
                plot = CropPlot(fid,target.x,target.y,0,self.sim.clock.minute)
                self.sim.state.crops[key] = plot
                self.assertNotIn('reap_plot',self.choose(target,None)[1])
                plot.mature = True
                before = self.inv.count(crop.harvest_item)
                cargo = set(self.sim.state.cargo)
                seeds = self.inv.count(crop.seed_item)
                self.choose(target,'reap_plot')
                self.assertNotIn(key,self.sim.state.crops)
                # Heavy grain leaves one physical bundle at the exact plot.
                created = set(self.sim.state.cargo) - cargo
                if created:
                    from worldseed.systems.cargo_state import ground
                    uid, = created
                    bundle = self.sim.state.cargo[uid]
                    self.assertEqual((bundle.kind,bundle.holder),('bundle',ground(target)))
                    self.assertGreaterEqual(bundle.items[crop.harvest_item],4)
                    self.assertEqual(self.inv.count(crop.harvest_item),before)
                else:
                    self.assertGreater(self.inv.count(crop.harvest_item),before)
                self.assertGreater(self.inv.count(crop.seed_item),seeds)
                self.assertNotIn('reap_plot',self.choose(target,None)[1])

    def test_approach_harvest_and_reject_replaced_plot(self):
        target = self.origin.moved(1,0)
        key = pos_key(target.x,target.y,target.z)
        plots = self.sim.state.crops
        plots[key] = CropPlot('core:wheat',target.x,target.y,0,0,mature=True)
        def switch(*a,**kw):
            plots[key] = replace(plots[key],crop_id='core:turnip')
            return 'reap_plot'
        with patch.object(app,'_select',side_effect=switch):
            message = app._world_context_menu(self.ctx,_fake_term([]),target)
        self.assertIn('no longer ready',message)
        self.assertEqual(plots[key].crop_id,'core:turnip')
        self.assertEqual(self.sim.player_pos,self.origin)
        self.choose(target,'reap_plot')
        self.assertEqual(self.sim.player_pos,target)
        self.assertNotIn(key,plots)

    def test_pile_can_be_collected_per_stack_or_in_one_transfer(self):
        sim = self.sim
        target = self.origin.moved(1, 0)
        key = pos_key(target.x, target.y, 0)
        pile = GroundPile(target.x, target.y, 0, {'core:stone': 3, 'core:wood': 2})
        sim.state.ground_piles[key] = pile
        start = sim.clock.minute
        stones, wood = self.inv.count('core:stone'), self.inv.count('core:wood')
        _, rows = self.choose(target, 'pickup_stack:core:stone')
        self.assertIn('×3', rows['pickup_stack:core:stone'])
        self.assertEqual(self.inv.count('core:stone'), stones + 3)
        self.assertEqual(pile.items, {'core:wood': 2})
        pile.items['core:stone'] = 1
        self.choose(target, 'pickup')
        self.assertEqual(self.inv.count('core:stone'), stones + 4)
        self.assertEqual(self.inv.count('core:wood'), wood + 2)
        self.assertNotIn(key, sim.state.ground_piles)
        self.assertEqual(sim.clock.minute, start)

    def test_remembered_cells_never_open_actions(self):
        target = self.origin.moved(1, 0)
        self.sim.visible_tiles_set.remove(pos_key(target.x, target.y, 0))
        with patch.object(app, '_select') as menu:
            self.assertEqual(app._world_context_menu(self.ctx, _fake_term([]), target), app.UI_BACK)
        menu.assert_not_called()

    def test_lost_sight_while_menu_is_open_cancels_the_transfer(self):
        target = self.origin.moved(1, 0)
        key = pos_key(target.x, target.y, 0)
        pile = GroundPile(target.x, target.y, 0, {'core:stone': 3})
        self.sim.state.ground_piles[key] = pile
        def lose_sight(*args, **kwargs):
            self.sim.visible_tiles_set.clear()
            return 'pickup'
        with patch.object(app, '_select', side_effect=lose_sight):
            result = app._world_context_menu(self.ctx, _fake_term([]), target)
        self.assertIn('sight', result)
        self.assertEqual(pile.items, {'core:stone': 3})

    def test_paged_popup_cancel_leaves_every_stack_unchanged(self):
        target = self.origin
        items = dict.fromkeys(list(self.registry.items)[:25], 2)
        pile = GroundPile(target.x, target.y, 0, items)
        self.sim.state.ground_piles[pos_key(target.x, target.y, 0)] = pile
        before = self.sim.state.to_dict()
        # The field menu retains one personal action. Wait lives in the Action Hub.
        term = _fake_term(['PGDN', 'END', 'PGUP', 'ESC'], size=(48, 16))
        self.assertEqual(app._world_context_menu(self.ctx, term, target), app.UI_BACK)
        self.assertIn('Interact with this location', term.frames[-2])
        self.assertIn('Examine tile', term.frames[-2])
        self.assertIn('Page 2/3', term.frames[-1])
        self.assertEqual(self.sim.state.to_dict(), before)
        for frame in term.frames:
            self.assertLessEqual(len(frame.splitlines()), 16)
            self.assertLessEqual(max(map(len, frame.splitlines())), 48)

    def test_water_warnings_and_collection_reasons_match_the_clicked_source(self):
        target = self.origin.moved(1, 0)
        with patch.object(self.sim, 'water_access', return_value=WaterAccess('fresh')) as access, \
             patch.object(self.sim, 'execute') as execute:
            message, rows = self.choose(target, 'collect_here')
            self.assertIn('illness', rows['drink_here'])
            self.assertIn('pot', message)
            execute.assert_not_called()
            self.choose(target, 'drink_here')
            access.assert_called_with(target=target)
            self.assertIsInstance(execute.call_args.args[0], app.DrinkCommand)
            self.assertEqual(execute.call_args.args[0].target, target)


class CabinContextTests(unittest.TestCase):
    prepared_simulation = cabin.HomesteadAccessUITests.prepared_simulation
    setUp = cabin.HomesteadAccessUITests.setUp

    def test_right_click_uses_the_exact_cabin_threshold(self):
        threshold = doorway(self.site)[0]
        self.sim.visible_tiles_set.add(pos_key(*threshold))
        with patch.object(app, '_select', return_value='enter_interior'):
            app._world_context_menu(self.ctx, _fake_term([]), WorldPos(*threshold))
        self.assertEqual(self.sim.interiors.current_plan().building_id, self.site['uid'])


class VillageContextTests(unittest.TestCase):
    def test_building_body_requires_visible_unlocked_physical_door(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        registry = ContentRegistry.load(DATA_DIR)
        fixture = build_fixture('village_street', registry, Path(directory), width=640, height=480, zoom=28)
        self.addCleanup(fixture.close)
        sim = fixture.sim
        ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id, registry=registry)
        physical = sim.settlement_physicalization
        door = next(row for row in sim.state.door_security.values() if row.role == 'entrance'
                    and physical.frontage_for(row.property_id) == sim.player_pos)
        key = pos_key(door.x, door.y, door.z)
        sim.visible_tiles_set.remove(key)
        with patch.object(app, '_select', return_value=None) as menu:
            app._building_context_menu(ctx, _fake_term([]), door.property_id, 'body')
        self.assertNotIn('enter_via_door', dict(menu.call_args.args[2]))
        sim.visible_tiles_set.add(key)
        door.locked = True
        with patch.object(app, '_select', return_value='enter_via_door'):
            result = app._building_context_menu(ctx, _fake_term([]), door.property_id, 'body')
        self.assertIn('locked', result)
        self.assertIsNone(sim.interiors.player_presence())
        door.locked = False
        with patch.object(app, '_select', return_value='enter_via_door'):
            app._building_context_menu(ctx, _fake_term([]), door.property_id, 'body')
        self.assertEqual(sim.interiors.current_plan().door_uid, door.uid)


class IndoorPickupTests(unittest.TestCase):
    prepared_simulation = indoor.InteriorEngineTests.prepared_simulation

    def setUp(self):
        self.sim, self.plan = self.prepared_simulation()
        self.actor = self.sim.interiors.player_presence()
        self.ctx = SimpleNamespace(sim=self.sim, player_id=self.sim.player_id, registry=self.sim.registry)
        self.inv = self.sim.entities.get(self.sim.player_id, Inventory)

    def test_right_click_one_floor_stack_leaves_neighbors_and_other_items(self):
        x, y = self.actor.x, self.actor.y
        first = InteriorPile('selected', x, y, {'core:wood': 3, 'core:stone': 1})
        second = InteriorPile('other', x+90, y, {'core:wood': 2})
        self.plan.piles.extend((first, second))
        before = self.sim.state.to_dict()
        term = _fake_term(['DOWN', 'ESC'])
        app._interior_context_menu(self.ctx, term, x, y, 'pile', first.uid)
        self.assertEqual(self.sim.state.to_dict(), before)
        self.assertIn('×3', term.frames[0])
        # First row is the entire selected pile, followed by sorted stacks.
        term = _fake_term(['UI_SELECT:2'])
        app._interior_context_menu(self.ctx, term, x, y, 'pile', first.uid)
        self.assertEqual(self.inv.count('core:wood'), 7)
        self.assertEqual(first.items, {'core:stone': 1})
        self.assertEqual(second.items, {'core:wood': 2})
        self.sim.execute(app.PickupCommand(self.sim.player_id))
        self.assertFalse(self.plan.piles)
        self.assertEqual(self.inv.count('core:wood'), 9)
        self.assertEqual(self.inv.count('core:stone'), 1)

    def test_wall_blocks_floor_menu_and_direct_command(self):
        x, y = self.actor.x, self.actor.y
        pile = InteriorPile('behind-wall', x+600, y, {'core:wood': 9})
        self.plan.piles.append(pile)
        self.plan.walls.append(InteriorRect(x+300, y-500, 100, 1000))
        note = app._interior_context_menu(self.ctx, _fake_term([]), x, y, 'pile', pile.uid)
        self.assertIn('Walls', note)
        self.sim.execute(app.PickupCommand(self.sim.player_id, interior_pile_uid=pile.uid))
        self.assertEqual(pile.items, {'core:wood': 9})
        self.assertEqual(self.inv.count('core:wood'), 4)


class PaintedResourceTests(unittest.TestCase):
    def test_crown_resolves_only_current_opaque_clipped_pixels(self):
        root, ground = (1, 0, 0), (1, -1, 0)
        snapshot = SimpleNamespace(current_cells={root, ground}, objects=(), actors=(),
                                   resources=((root, FeatureView('core:oak_tree')),))
        crown = SpriteCommand('feature:0:1:0:core:oak_tree:mature:crown', 'art', 1, bytes([255])*4,
                              1, 1, (20., 20., 80., 80.), ((20., 20., 70., 80.),))
        def resolve(command, pixel=(30, 30)):
            return resource_at_pointer(snapshot, [command], pixel, ground)
        self.assertEqual(resolve(crown), root)
        self.assertEqual(resolve(crown, (75, 30)), ground)
        self.assertEqual(resolve(replace(crown, rgba=bytes(4))), ground)
        self.assertEqual(resolve(replace(crown, remembered=True)), ground)
        snapshot.objects = (SimpleNamespace(foot=SimpleNamespace(cell=ground)),)
        self.assertEqual(resolve(crown), ground)
        snapshot.objects = ()
        from worldseed.ui.gpu_terminal import GpuTerminal
        from worldseed.ui.pygame_terminal import PygameTerminal
        term = GpuTerminal.__new__(GpuTerminal)
        snapshot.camera = SimpleNamespace(center=SimpleNamespace(z=0))
        term._snapshot, term._world_commands, term._last_mouse = snapshot, (crown,), (30, 30)
        with patch.object(PygameTerminal, 'read_key', side_effect=['UI_WORLD_MENU:1:-1', 'UI_WORLD:1:-1']):
            self.assertEqual(term.read_key(), 'UI_WORLD_MENU:1:0')
            self.assertEqual(term.read_key(), 'UI_WORLD:1:-1')
        snapshot.current_cells.remove(root)
        self.assertEqual(resolve(crown), ground)
