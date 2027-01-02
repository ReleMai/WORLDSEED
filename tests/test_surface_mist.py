"""Exterior visibility, narrow streets and the final OpenGL mist composite."""
from dataclasses import replace
from types import SimpleNamespace
import sys
import unittest

from tests.test_gpu_visibility_shader import _OffscreenWindowContext
from worldseed.core.coords import WorldPos
from worldseed.presentation.gl_atmosphere import AtmosphereFrame, GLAtmospherePass, WorldLight
from worldseed.presentation.sight_mask import sight_mask, weather_window
from worldseed.sim.engine import Simulation


class SurfaceVisibilityTests(unittest.TestCase):
    def test_daylight_extends_only_surface_sight_with_existing_cap_and_weather(self):
        weather = {'visibility': 8, 'fog': 0}
        light = SimpleNamespace(ambient_light=60000)
        sim = SimpleNamespace(player_attribute=lambda _: 5, player_skill=lambda _: 0,
            has_talent=lambda _: False, clock=SimpleNamespace(minute=720),
            environment=SimpleNamespace(visual_conditions=lambda *_: (weather, light)))
        surface = WorldPos(0, 0)
        self.assertEqual(Simulation.visibility_radius(sim, surface), 11)
        sim.world = SimpleNamespace(settlement_plan_version=25)
        self.assertEqual(Simulation.visibility_radius(sim, surface), 14)
        self.assertEqual(Simulation.visibility_radius(sim, WorldPos(0, 0, -1)), 5)
        light.ambient_light = 8000
        self.assertEqual(Simulation.visibility_radius(sim, surface), 3)
        light.ambient_light = 60000
        weather.update(visibility=4, fog=65)
        self.assertEqual(Simulation.visibility_radius(sim, surface), 4)
        weather.update(visibility=8, fog=0)
        sim.player_attribute = lambda _: 60
        self.assertEqual(Simulation.visibility_radius(sim, surface), 16)

    def test_daylight_perk_affects_live_sight_but_preserves_preview_range(self):
        from worldseed.systems import talents
        clock=SimpleNamespace(minute=720)
        light=SimpleNamespace(ambient_light=60000)
        sim=SimpleNamespace(clock=clock,player_attribute=lambda _:5,player_skill=lambda _:0,
                            has_talent=lambda _:False,
                            environment=SimpleNamespace(visual_conditions=lambda *_: ({},light)))
        surface=WorldPos(0,0)
        plain=Simulation.visibility_radius(sim,surface)
        sim.state=SimpleNamespace(player_talent_tree={})
        self.assertEqual(Simulation.visibility_radius(sim,surface),plain)
        slot=talents.slots("survival")["clear"]
        sim.state.player_talent_tree["survival"]=(1<<(slot+1))-1
        self.assertEqual(Simulation.visibility_radius(sim,surface),plain+1)

    @staticmethod
    def sample(mask, x, y):
        left, top, right, bottom = mask.bounds
        u = int((x-left)*mask.image_w/(right-left))
        v = int((y-top)*mask.image_h/(bottom-top))
        offset = (v*mask.image_w+u)*4
        return mask.rgba[offset:offset+4]

    def test_one_cell_street_has_solid_center_and_soft_edges_at_all_game_zooms(self):
        for size in (28, 40, 56):
            mask = sight_mask(((0, 0, size, 7*size),), size, ground=True)
            self.assertGreater(self.sample(mask, size/2, 3*size)[3], 235)
            self.assertLess(self.sample(mask, 0, 3*size)[3], 85)

    def test_observed_roofs_protect_street_colour_without_exposing_it_to_rain(self):
        road = frozenset((0, y, 0) for y in range(-5, 6))
        roofs = frozenset((x, y, 0) for x in (-2, -1, 1, 2) for y in range(-5, 6))
        mask = weather_window(road, 40, roofs)
        self.assertGreater(self.sample(mask, 20, 20)[0], 240)
        roof = self.sample(mask, -40, 20)
        self.assertGreater(roof[0], 220)
        self.assertEqual(roof[3], 0)
        self.assertIs(mask, weather_window(road, 40, roofs))

    def test_player_shoulder_next_to_a_roof_never_opens_an_empty_cutout(self):
        from tests.test_gpu_buildings import FakeMaterials
        from worldseed.presentation.gpu_buildings import PreparedBuildingShell
        from worldseed.presentation.gpu_scene_bridge import prepare_gpu_frame
        from worldseed.presentation.worldspace import WorldCamera, WorldFoot
        from worldseed.systems.building_shells import BuildingShell

        lane = frozenset((0, y, 0) for y in range(-4, 5))
        roof = BuildingShell('house', '', 'residence', 'core:residence',
            tuple((x, y) for x in (-2, -1) for y in range(-2, 2)),
            None, '', 0, 'rectangular', (-2, -2, -1, 1))
        seen = frozenset((-1, y, 0) for y in range(-2, 2))
        viewer = WorldFoot(.02, .5, 0)
        frame = prepare_gpu_frame(camera=WorldCamera(viewer, 320, 240, 30),
            terrain_by={cell: 'core:grass' for cell in lane}, resource_by={},
            resource_style=lambda _: {}, resource_defs={}, visible_cells=lane,
            discovered_cells=lane, viewer=viewer, materials=FakeMaterials(),
            buildings=(PreparedBuildingShell(roof, seen),))
        house = next(c for c in frame.scenery if c.visual_id == 'building:house')
        self.assertEqual(len(house.clip_rects), len(seen))
        self.assertEqual(len(frame.ground), len(lane))
        self.assertEqual(house.fade_radius, 0.)
        self.assertIsNotNone(frame.ground[0].sight_mask)
        self.assertIsNone(house.sight_mask)
        self.assertTrue(all(c-a == 2*30 for a,b,c,d in house.clip_rects))
        actor = next(c for c in frame.scenery if c.visual_id == 'actor:gpu-viewer')
        self.assertLess(frame.scenery.index(actor),frame.scenery.index(house))
        self.assertIsNone(actor.sight_mask)


class MistPixels(unittest.TestCase):
    def test_only_sky_and_static_mist_reach_unknown_or_last_seen_pixels(self):
        try:
            import moderngl
            context = moderngl.create_standalone_context(
                require=330, **({} if sys.platform == 'win32' else {'backend': 'egl'}))
        except Exception as exc:
            self.skipTest('OpenGL 3.3 unavailable: '+type(exc).__name__)
        self.addCleanup(context.release)
        size = (192, 32)
        texture = context.texture(size, 4)
        self.addCleanup(texture.release)
        target = context.framebuffer(color_attachments=[texture])
        self.addCleanup(target.release)
        post = GLAtmospherePass(_OffscreenWindowContext(context, target), *size)
        self.addCleanup(post.close)
        unknown = bytes(4)*64
        remembered = bytes((172, 108, 71, 0))*64
        live = bytes((172, 108, 71, 255))*64
        post.scene_color.write((unknown+remembered+live)*size[1])

        def render(frame):
            post.present(frame)
            return target.read(components=3, alignment=1)

        noon = AtmosphereFrame(720, sun=1., outdoors=True)
        base = render(noon)
        moved = render(replace(noon, camera_pixel_x=8.))
        self.assertEqual(base[24:192], moved[:168])
        self.assertGreater(min(base[:192]), 0)
        self.assertGreater(len(set(base[:192:3])), 1)
        self.assertLess(max(base[:192:3]), min(base[192:384:3]))
        self.assertLess(max(base[192:384:3]), min(base[384:576:3]))
        changed = render(replace(noon, elapsed_seconds=24., fog=1., snow=1.,
                                 lights=(WorldLight(96.,16.,128.,2.),)))
        self.assertEqual(base[:384], changed[:384])
        self.assertNotEqual(base[384:576], changed[384:576])
        self.assertLess(sum(render(replace(noon, sun=.1))[:192]), sum(base[:192]))
        self.assertEqual(render(replace(noon, outdoors=False))[:192], bytes(192))
