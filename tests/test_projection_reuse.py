"""CPU checks for reuse of projected outdoor artwork without sharing visibility."""
from dataclasses import replace
import unittest

from worldseed.presentation.gl_worldspace import GroundTexture, GroundBlend, SightMask, SpriteCommand
from worldseed.presentation.gpu_buildings import PreparedBuildingShell, facade_backings
from worldseed.presentation.gpu_objects import PreparedObject
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource, _joined_layer
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.building_shells import BuildingShell


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.materials = GpuMaterialSource(None)
        self.camera = WorldCamera(WorldFoot(.5, .5), 101, 73, 28)
        self.shell = BuildingShell('house', '', 'home', 'core:house',
            ((0, -1), (1, -1), (0, -2)), None, '', 0, 'rectangular', (0, -2, 1, -1))
        self.row = PreparedBuildingShell(self.shell, frozenset({(0, -1, 0)}))
        self.texture = GroundTexture('public', 1, bytes(4), 1, 1, (.5, .5, .5))
        blend = GroundBlend((0, 0), (self.texture,)*8, (.1,)*4, (.5, .5, .5))
        self.ground = SpriteCommand('ground:0', 'public', 1, bytes(4), 1, 1,
                                    (0, 0, 28, 28), ((0, 0, 101, 73),), ground=blend)

    def test_backing_pan_reuses_material_but_rechecks_mask_bounds_and_clips(self):
        first = facade_backings((self.row,), (), (self.ground,), self.camera, 512,
                                materials=self.materials)
        self.assertTrue(first)
        mask = SightMask("seen", 1, bytes(4), 1, 1, (0, 0, 99, 71))
        moved = replace(self.camera, center=WorldFoot(.73, .41), width_px=99, height_px=71)
        ground = replace(self.ground, fade_center=(3, 4))
        rows = facade_backings((self.row,), (), (ground,), moved, 512, materials=self.materials, mask=mask)
        self.assertIs(first[0].ground, rows[0].ground)
        self.assertEqual(rows, facade_backings((self.row,), (), (ground,), moved, 512, mask=mask))
        for row in rows:
            x, y = moved.to_screen(WorldFoot(*row.ground.cell))
            self.assertEqual(row.bounds, (x, y, x+moved.scale, y+moved.scale))
            self.assertEqual(row.clip_rects, ((0., 0., 99, 71),))
            self.assertIs(row.sight_mask, mask)
            self.assertEqual(row.fade_center, (3, 4))
        far = replace(moved, center=WorldFoot(19, 23))
        self.assertFalse(facade_backings((self.row,), (), (ground,), far, 512, materials=self.materials))

    def test_ground_identity_memory_and_limit_rechecked(self):
        def render(command, memory=False, limit=512):
            live, old = ((), (self.row,)) if memory else ((self.row,), ())
            return facade_backings(live, old, (command,), self.camera, limit, materials=self.materials)

        first = render(self.ground)[0]
        neighbor = replace(self.texture, revision=2)
        changed = replace(self.ground, ground=replace(self.ground.ground, neighbors=(neighbor,)*8))
        current, = render(changed, limit=1)
        self.assertNotEqual(first.ground.binding_key, current.ground.binding_key)
        self.assertFalse(current.remembered)
        self.assertTrue(all(r.remembered for r in render(changed, True)))
        self.assertFalse(render(replace(changed, ground=replace(changed.ground, kind=-1))))
        self.assertFalse(render(changed, limit=0))

    def test_connected_props_keep_admission_and_memory_separate(self):
        road = PreparedObject('piece:1', 'settlement_piece', 'soil', WorldFoot(.5, .5), category='road')
        paving = {(0, 0, 0): 'soil'}
        def layer(live, rows=(road,)):
            return _joined_layer(self.materials, rows, frozenset(paving), frozenset(), frozenset(), paving, live)
        initial = layer(True)
        self.assertIs(layer(True), initial)
        self.assertIsNot(initial, layer(False))
        paving[(1, 0, 0)] = 'stone'
        joined = layer(True)
        self.assertNotEqual(initial[0][0].variant, joined[0][0].variant)
        self.assertEqual(road.variant, 0)
        self.assertFalse(layer(True, ())[0])
        self.assertEqual(len(self.materials.object_layers), 2)
