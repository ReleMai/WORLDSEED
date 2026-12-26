"""Check outdoor shading, occlusion and the separation of memory from live sight."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from tests import test_gpu_ground_shader as raster
from worldseed.presentation.gl_atmosphere import AtmosphereFrame
from worldseed.presentation.gpu_ground import SURFACE_DETAIL
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.gpu_sun_shadows import solar_position, sun_offset
from worldseed.presentation.live_gpu_scene import exterior_lights
from worldseed.presentation.worldspace import WorldFoot
from worldseed.world.lighting import LightingSystem


class OutdoorLighting(unittest.TestCase):
    def test_climate_clock_controls_relief_and_shadows_together(self):
        for day in (0, 30, 60, 90):
            start = day * 1440
            clock = LightingSystem().at(start)
            dawn = start + clock.sunrise_minute
            dusk = start + clock.sunset_minute
            self.assertIsNone(sun_offset(dawn-1, 32))
            self.assertIsNone(sun_offset(dusk+1, 32))
            self.assertGreater(sun_offset(dawn+45, 32)[0], 0)
            self.assertLess(sun_offset(dusk-45, 32)[0], 0)
            fx = AtmosphereFrame(dawn+45, outdoors=True)
            self.assertGreater(fx.surface_light()[2], replace(fx, cloud=1.).surface_light()[2])
            self.assertEqual(fx.surface_light()[2], solar_position(fx.minute)[2])
            self.assertEqual(replace(fx, outdoors=False).surface_light(), (0.,)*4)
            self.assertTrue(all(0. < c <= 1.34 for c in fx.terrain_grade()))

    def test_visible_hearth_can_neither_light_through_a_wall_nor_reveal_an_unknown_cell(self):
        hearth = SimpleNamespace(kind='structure', foot=WorldFoot(.5,.5,0), content_id='camp')
        sim = SimpleNamespace(registry=SimpleNamespace(
            terrains={'floor':SimpleNamespace(blocks_sight=False)},
            structures={'camp':SimpleNamespace(tags=('fire',), warmth=12)}),
            building=SimpleNamespace(blocks_sight=lambda p:(p.x,p.y)==(1,0)))
        cells = {(x,y,0) for x in range(-2,3) for y in range(-2,3)}
        cells.remove((-1,0,0))
        terrain = tuple((p,'floor') for p in cells)
        self.assertEqual(exterior_lights(sim, [], [hearth], terrain, (), cells-{(0,0,0)}), ())
        light, = exterior_lights(sim, [], [hearth], terrain, (), cells)
        self.assertEqual(light.intensity, 72)
        for dx,dy in ((1,0), (2,0), (1,1), (-1,0), (-2,0)):
            self.assertFalse(light.spill & 1 << ((dy+2)*5+dx+2))
        self.assertTrue(light.spill & 1 << 22)

    def test_all_bundled_surfaces_have_distinct_cached_relief(self):
        try:
            import pygame
        except ImportError:
            self.skipTest('pygame required for JPEG decoding')
        source = GpuMaterialSource(pygame)
        heights = set()
        for name in set(SURFACE_DETAIL.values()):
            material = source.ground_detail(name)
            self.assertIs(material, source.ground_detail(name))
            self.assertEqual(material[3:], (320,320))
            height = material[2][3::4]
            self.assertGreater(len(set(height)), 5, name)
            heights.add(height)
        self.assertEqual(len(heights), len(set(SURFACE_DETAIL.values())))


class SurfaceRaster(unittest.TestCase):
    setUp = raster.GroundShaderRasterContracts.setUp

    def pixels(self, row, seconds, light):
        self.renderer.draw([row], target=self.target, clear=(0.,)*4,
                           ground_light=light, frame_time_seconds=seconds)
        return self.target.read(components=4, alignment=1)

    def test_water_moves_only_in_live_sight(self):
        water = replace(raster.material('water', (32,72,98)), kind=-1)
        base = raster.command((0,0), water, scale=128.)
        live = replace(base, ground=replace(base.ground, kind=-1))
        memory = replace(live, remembered=True)
        sun = (.5,.25,1.,0.)
        self.assertNotEqual(self.pixels(live,0,sun), self.pixels(live,2,sun))
        self.assertEqual(self.pixels(memory,0,sun), self.pixels(memory,2,sun))

    def test_height_channel_changes_shading_and_never_makes_holes(self):
        raw = bytes(c for y in range(16) for x in range(16)
                    for c in (139,122,77,x*17))
        tex = raster.GroundTexture('soil',1,raw,16,16,(.5,.4,.3),kind=1)
        base = raster.command((0,0),tex,scale=128.)
        row = replace(base, ground=replace(base.ground,kind=1))
        morning = self.pixels(row,0,(.8,.3,1.,0.))
        evening = self.pixels(row,0,(-.8,.3,1.,0.))
        self.assertNotEqual(morning,evening)
        self.assertEqual(set(morning[3::4]), {255})
