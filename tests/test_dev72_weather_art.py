"""Raster and snapshot checks for the rain, fog, snow and fire changes."""
from dataclasses import replace
import unittest
from unittest.mock import patch

from tests import test_gpu_ground_shader as ground
from tests import test_gpu_rain_quality as weather
from tests import test_live_gpu_scene as live
from worldseed.presentation.live_gpu_scene import capture_live_scene
from worldseed.systems.state import StructureInstance, pos_key


class WeatherRasterTests(unittest.TestCase):
    width, height = 512, 384
    setUpClass = classmethod(weather.GPURainQuality.setUpClass.__func__)
    tearDownClass = classmethod(weather.GPURainQuality.tearDownClass.__func__)
    setUp = weather.GPURainQuality.setUp
    render = weather.GPURainQuality.render

    def test_fog_moves_with_wind_and_stays_world_aligned(self):
        before = self.render(fog=.9, wind_x=.9)
        self.assertTrue(before == self.render(fog=.9, wind_x=.9))
        self.assertFalse(before == self.render(fog=.9, wind_x=-.9))
        self.assertFalse(before == self.render(fog=.9, wind_x=.9, elapsed_seconds=5.))
        moved = self.render(fog=.9, wind_x=.9, camera_pixel_x=11.)
        errors = []
        for y in range(0, self.height, 3):
            for x in range(0, self.width-11, 3):
                i = (y*self.width+x)*3
                errors.append(abs(before[i+33]-moved[i]))
        self.assertLess(sum(errors)/len(errors), .02)

    def test_snow_falls_toward_bottom_of_display(self):
        dry = self.render()[::3]
        def flakes(seconds):
            pixels = self.render(snow=1., elapsed_seconds=seconds)[::3]
            return [a-b for a, b in zip(pixels, dry)]
        before, after = flakes(2.), flakes(2.06)
        # Readback starts at the bottom. The two layers travel ~2 and 3 px.
        def match(dy):
            return sum(before[i]*after[i+dy*self.width]
                       for i in range(4*self.width, len(before)-4*self.width))
        self.assertGreater(max(match(-2), match(-3)), max(match(2), match(3))*2)


class WetGroundTests(unittest.TestCase):
    setUp = ground.GroundShaderRasterContracts.setUp

    def pixels(self, *, memory=False, **options):
        cell = replace(ground.command((0, 0), scale=128.), remembered=memory)
        self.renderer.draw((cell,), target=self.target, **options)
        return self.target.read(components=3, alignment=1)

    def test_surface_stays_wet_after_rain_but_only_rain_splashes(self):
        damp = self.pixels(wetness=.8)
        self.assertFalse(damp == self.pixels())
        self.assertTrue(damp == self.pixels(wetness=.8, frame_time_seconds=2.))
        rain = dict(wetness=.8, ground_light=(0., 0., 0., 1.))
        self.assertFalse(self.pixels(**rain) == self.pixels(**rain, frame_time_seconds=2.))
        self.assertTrue(self.pixels(memory=True, **rain) == self.pixels(memory=True))

    def test_full_roof_and_sight_boundary_exclude_ground_effects(self):
        cover = self.context.texture((128, 128), 1, bytes([255])*128**2)
        self.addCleanup(cover.release)
        mask = self.context.texture((2, 2), 4, bytes(16))
        self.addCleanup(mask.release)
        rain = dict(wetness=.8, ground_light=(0., 0., 0., 1.))
        dry = self.pixels()
        self.assertTrue(dry == self.pixels(**rain, weather_cover=cover))
        self.assertTrue(dry == self.pixels(**rain, weather_window=(mask, (0, 0, 128, 128))))


class ColdHearthTests(unittest.TestCase):
    setUpClass = classmethod(live.LiveGpuSceneContracts.setUpClass.__func__)
    fixture = live.LiveGpuSceneContracts.fixture
    camera = live.LiveGpuSceneContracts.camera

    def test_rain_damped_camp_loses_flame_and_light_together(self):
        with self.fixture() as fixture:
            sim = fixture.sim
            p = sim.player_pos
            sim.state.structures[pos_key(p.x, p.y, p.z)] = StructureInstance(
                "core:campfire", p.x, p.y, p.z)
            for damped in (True, False):
                with patch.object(sim.building, "damped_station", return_value=damped):
                    scene = capture_live_scene(sim, self.camera(sim))
                camp = next(x for x in scene.objects if x.content_id == "core:campfire")
                self.assertEqual(camp.damped, damped)
                self.assertEqual(any(x.cell == camp.foot.cell and x.structure
                                     for x in scene.fires), not damped)
