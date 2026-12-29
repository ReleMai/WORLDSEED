"""Regression coverage for street transitions and standing indoor silhouettes."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from tests import test_gpu_interiors as indoor
from tests.test_worldspace_gpu_art import FakeContext, command
from worldseed.presentation.gl_worldspace import (
    GLWorldspaceRenderer, GPUBackendUnavailable, SightMask,
)
from worldseed.presentation.live_gpu_scene import capture_live_scene


class ExitTextureTests(TestCase):
    def test_first_exterior_upload_cannot_evict_the_weather_pass_mask(self):
        renderer = GLWorldspaceRenderer(FakeContext(), 640, 480, texture_budget=4096)
        self.addCleanup(renderer.close)
        window = SightMask("window", 1, bytes(32 * 32 * 4), 32, 32, (0, 0, 32, 32))
        texture = renderer.weather_texture(window)
        texture.use(location=11)
        # A new exterior draw can replace the entire indoor art cache before
        # the post pass binds this same texture a second time.
        for index in range(100):
            renderer.bank.texture_for(command(texid=f"exterior:{index}"))
        self.assertGreater(renderer.bank.evictions, 0)
        self.assertEqual(texture.released, 0)
        self.assertIs(texture, renderer.weather_texture(window))
        texture.use(location=2)
        self.assertEqual(texture.uses, [11, 2])
        # A pair of full-size masks exceeds the weather cache's own budget.
        for revision in (2, 3):
            other = renderer.weather_texture(replace(window, revision=revision,
                image_w=256, image_h=256, rgba=bytes(256 * 256 * 4)))
        self.assertEqual(texture.released, 1)
        renderer.close()
        self.assertEqual(other.released, 1)
        with self.assertRaises(GPUBackendUnavailable):
            renderer.weather_texture(window)


class InteriorBillboards(TestCase):
    def setUp(self):
        self.fixture = indoor.GPUInteriorContracts()
        self.sim, self.plan, self.player, self.actors = self.fixture.fixture()
        self.camera = self.fixture.camera(self.sim)

    def test_visible_person_keeps_head_above_floor_edge_but_not_floor_shadow(self):
        # Only a sliver beneath this occupant is visible. The adjacent
        # partition still blocks the other living occupant.
        before = self.plan.to_dict(), self.player.to_dict()
        with patch("worldseed.presentation.gpu_interiors.visible_floor_rects",
                   return_value=((2100, 3000, 2250, 3200), (6800, 2800, 7200, 3200))):
            snapshot = capture_live_scene(self.sim, self.camera)
        self.assertEqual([a.uid for a in snapshot.interior_scene.actors], ["npc:visible"])
        frame = snapshot.gpu_frame(materials=indoor.Materials(), registry=None,
                                   resource_style=lambda _: {})
        body = next(c for c in frame.scenery if c.visual_id == "interior-actor:npc:visible")
        contact = next(c for c in frame.scenery if c.visual_id == "interior-actor-contact:npc:visible")
        self.assertEqual(body.clip_rects, (body.bounds,))
        self.assertIsNone(body.sight_mask)
        self.assertLess(body.bounds[1], min(c.bounds[1] for c in frame.ground))
        self.assertNotEqual(contact.clip_rects, (contact.bounds,))
        self.assertIs(frame.scenery[-2], body)
        self.assertEqual(frame.scenery[-1].visual_id, "interior-actor:player")
        self.assertEqual(before, (self.plan.to_dict(), self.player.to_dict()))

    def test_head_over_live_floor_cannot_reveal_someone_standing_in_memory(self):
        with patch("worldseed.presentation.gpu_interiors.visible_floor_rects",
                   return_value=((2000, 2000, 2500, 3000),)), patch(
                   "worldseed.presentation.gpu_interiors.remembered_floor_rects",
                   return_value=((2000, 3000, 2500, 3500),)):
            scene = capture_live_scene(self.sim, self.camera).interior_scene
        self.assertTrue(scene.memory_tiles)
        self.assertFalse(scene.actors)
