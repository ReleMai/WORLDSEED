"""Exercise retained RGBA updates on real SDL surfaces without a GPU."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from tests.test_gl_ui_surface import _Context
from worldseed.presentation.gl_ui_surface import GPUUICompositor, make_ui_surface
from worldseed.presentation.gl_worldspace import GPUBackendUnavailable


class LargeHUDUploads(unittest.TestCase):
    def setUp(self):
        try:
            import pygame
        except ImportError:
            self.skipTest("optional pygame dependency unavailable")
        self.pg = pygame
        # Odd stride in 512-byte blocks and a partial final 32-row band.
        self.width, self.height = 1501, 547
        self.surface = make_ui_surface(pygame, (self.width, self.height))
        self.ui = GPUUICompositor(_Context(), self.width, self.height)
        self.addCleanup(self.ui.close)
        self.ui.present_cached = lambda: None
        self.pixels = bytearray(self.width * self.height * 4)
        self.regions = []
        self.ui.texture.write = self.upload

    def upload(self, data, *, viewport=None, alignment):
        self.assertEqual(alignment, 1)
        self.regions.append(viewport)
        if viewport is None:
            self.assertIsInstance(data, memoryview)
            self.pixels[:] = data
            return
        x, y, width, height = viewport
        self.assertFalse(self.surface.get_locked())
        for row in range(height):
            a = ((y + row) * self.width + x) * 4
            b = row * width * 4
            self.pixels[a:a + width * 4] = data[b:b + width * 4]

    def present(self):
        self.regions.clear()
        self.ui.draw_hud(self.surface)
        self.assertFalse(self.surface.get_locked())
        expected = self.pg.image.tobytes(self.surface, "RGBA")
        self.assertEqual(self.pixels, expected)
        self.assertEqual(self.ui._last_hud, expected)

    def test_live_comparison_sees_all_channels_and_reuses_unchanged_snapshot(self):
        self.present()
        self.assertEqual(self.regions, [None])
        previous = self.ui._last_hud
        self.present()
        self.assertEqual(self.regions, [])
        self.assertIs(previous, self.ui._last_hud)
        for pos, color in [((0, 0), (0, 0, 0, 1)), ((127, 31), (15, 0, 0, 0)),
                           ((128, 32), (0, 16, 0, 0)), ((1499, 33), (0, 0, 1, 0)),
                           ((1500, 546), (1, 2, 3, 255))]:
            self.surface.set_at(pos, color)
        self.present()
        self.assertEqual(len(self.regions), 3)
        self.assertNotIn(None, self.regions)
        self.assertIs(previous, self.ui._last_hud)
        self.surface.fill((0, 0, 0, 0))
        self.present()
        self.assertEqual(len(self.regions), 3)
        self.present()
        self.assertEqual(self.regions, [])

    def test_damage_limit_menu_and_resize_reset(self):
        self.present()
        for i in range(8):
            self.surface.set_at((i, 32 * i), (17, 28, 5, 121))
        self.present()
        self.assertEqual(len(self.regions), 8)
        for i in range(9):
            self.surface.set_at((i, 32 * i), (0, 0, 0, 152))
        self.present()
        self.assertEqual(self.regions, [None])
        self.ui.draw(self.surface, [(0, 0, 10, 15)])
        self.assertIsNone(self.ui._last_hud)
        self.present()
        self.assertEqual(self.regions, [None])
        self.ui.resize(self.width + 1, self.height)
        self.assertIsNone(self.ui._last_hud)

    def test_failed_upload_cannot_mark_dirty_pixels_as_delivered(self):
        self.present()
        self.surface.set_at((1417, 331), (27, 14, 7, 122))
        with (patch.object(self.ui.texture, "write", side_effect=RuntimeError("lost context")),
              self.assertRaises(GPUBackendUnavailable)):
            self.ui.draw_hud(self.surface)
        self.assertFalse(self.surface.get_locked())
        self.assertIsNone(self.ui._last_hud)
        self.present()
        self.assertEqual(self.regions, [None])
