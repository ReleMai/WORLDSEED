"""Check profile projection independently of the live controls and simulation."""
from types import SimpleNamespace
import unittest

from worldseed.systems.pottery import BANDS, PATTERNS
from worldseed.ui.pottery_art import draw_wheel, vessel_surface


class WheelArtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import pygame
        cls.pg = pygame

    def test_projection_is_tight_and_reuses_no_mutable_pixels(self):
        pg = self.pg
        profiles = [p.profile() for p in PATTERNS.values()]
        for widths in profiles + [[14]*BANDS, [156]*BANDS, [14, 156]*12+[14]]:
            shape = widths.copy()
            image = vessel_surface(pg, widths, 216)
            self.assertEqual(image.get_width(), 2*max(widths))
            self.assertEqual(image.get_rect(), image.get_bounding_rect())
            self.assertEqual(image.get_at((0, 0)).a, 0)
            still = pg.image.tobytes(image, "RGBA")
            image.fill((0, 0, 0))
            same = vessel_surface(pg, widths, 216)
            self.assertEqual(pg.image.tobytes(same, "RGBA"), still)
            self.assertEqual(widths, shape)

    def test_spin_changes_light_and_slip_only_inside_the_studio(self):
        pg = self.pg
        canvas = pg.Surface((932, 602), pg.SRCALPHA)
        pattern = max(PATTERNS.values(), key=lambda p: p.height)
        bench = SimpleNamespace(pg=pg, canvas=canvas, phase=0, controls=[42, 30, 55],
                                pattern=pattern, work=SimpleNamespace(widths=[156]*BANDS))
        draw_wheel(bench)
        self.assertEqual(canvas.get_bounding_rect(), pg.Rect(100, 103, 412, 347))
        before = pg.image.tobytes(canvas, "RGBA")
        bench.phase = 1.2
        draw_wheel(bench)
        self.assertNotEqual(pg.image.tobytes(canvas, "RGBA"), before)
        self.assertEqual(canvas.get_bounding_rect(), pg.Rect(100, 103, 412, 347))
        self.assertEqual(bench.work.widths, [156]*BANDS)
