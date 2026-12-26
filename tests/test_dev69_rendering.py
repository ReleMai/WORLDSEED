"""Exercise the same detached viewport and bundled art as the live GPU game."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.gl_atmosphere import AtmosphereFrame
from worldseed.presentation.gl_worldspace import translate_commands
from worldseed.presentation.gpu_ground import ground_material
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource, prepare_gpu_frame
from worldseed.presentation.worldspace import WorldCamera, WorldFoot


class OutdoorWalkingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import pygame
        except ImportError as exc:
            raise unittest.SkipTest('pygame required for texture decoding') from exc
        cls.pg = pygame
        cls.definitions = dict(ContentRegistry.load(DATA_DIR).terrains)

    def setUp(self):
        self.materials = GpuMaterialSource(self.pg)
        self.terrain = {(0,0,0): 'core:grass', (1,0,0): 'core:forest', (2,0,0): 'core:sand'}

    def frame(self, x=.5, known=2, offset=(14,36)):
        camera = WorldCamera(WorldFoot(x,.5,0),640,480,28)
        return prepare_gpu_frame(camera=camera, terrain_by=self.terrain,
            resource_by={}, resource_defs={}, resource_style=lambda _: {},
            visible_cells={(0,0,0)}, discovered_cells=set(tuple(self.terrain)[:known]),
            viewer=camera.center, materials=self.materials, terrain_defs=self.definitions,
            viewport_offset=offset)

    def test_admission_and_frozen_memory_survive_fractional_walk(self):
        frame = self.frame()
        self.assertEqual((frame.visible_ground_cells, len(frame.ground)), (1,2))
        current, memory = frame.ground
        self.assertFalse(current.remembered)
        self.assertTrue(memory.remembered)
        self.assertEqual(memory.opacity, current.opacity)
        self.assertEqual(memory.ground.widths[1], 0.)
        self.assertEqual(current.clip_rects, ((14,36,654,516),))
        moved = self.frame(.75).ground[0]
        self.assertIs(moved.ground, current.ground)
        self.assertEqual(moved.bounds[0], current.bounds[0]-7)
        self.assertIs(moved.clip_rects, current.clip_rects)
        self.assertEqual(moved.sight_mask.bounds[0], current.sight_mask.bounds[0]-7)
        self.assertIs(moved.sight_mask.rgba, current.sight_mask.rgba)
        self.assertEqual(len(self.frame(known=1).ground), 1)
        self.terrain[(0,0,0)] = 'core:sand'
        self.assertNotEqual(self.frame(known=1).ground[0].texture_id, current.texture_id)

    def test_translation_shifts_clips_fades_and_mask_together(self):
        original = self.frame(offset=(0,0)).ground[0]
        def shift(rect):
            a,b,c,d = rect
            return (a+14,b+36,c+14,d+36)
        expected = replace(original, bounds=shift(original.bounds), fade_center=(14,36),
            clip_rects=tuple(map(shift,original.clip_rects)),
            sight_mask=replace(original.sight_mask,bounds=shift(original.sight_mask.bounds)))
        self.assertEqual(translate_commands((original,),14,36), (expected,))
        self.assertEqual(self.frame().ground[0].bounds, expected.bounds)
        self.assertEqual(self.frame().scenery[-1].bounds,
                         shift(self.frame(offset=(0,0)).scenery[-1].bounds))
        with self.assertRaises(ValueError):
            translate_commands((original,),float('nan'),0)
        with self.assertRaises(ValueError):
            translate_commands((object(),),14,36)

    def test_three_distinct_bundled_materials_and_read_only_lighting(self):
        ground = self.frame(known=3).ground
        self.assertEqual({r.texture_id for r in ground}, {
            'ground-detail:leafy_grass','ground-detail:forrest_ground_01','ground-detail:coast_sand_01'})
        self.assertTrue(all((r.image_w,r.image_h)==(320,320) for r in ground))
        self.assertEqual(len({r.rgba for r in ground}),3)
        weather = AtmosphereFrame(minute=720, cloud=.7)
        self.assertEqual(weather.terrain_grade(),replace(weather,elapsed_seconds=5.).terrain_grade())
        self.assertNotEqual(weather.terrain_grade(),replace(weather,minute=0).terrain_grade())

    def test_water_depth_softens_without_blurring_walls(self):
        definitions = dict(self.definitions)
        for name, tag, passable in [('shallows','water',True), ('depth','water',False),
                                    ('wall','rock',False)]:
            definitions[name] = SimpleNamespace(tags=('surface',tag), passable=passable)
        terrain = {(0,0,0):'shallows', (1,0,0):'depth', (-1,0,0):'wall'}
        _, blend = ground_material(self.materials,(0,0,0),'shallows',terrain,set(terrain),definitions)
        self.assertEqual(blend.widths, (0.,.42,0.,0.))
