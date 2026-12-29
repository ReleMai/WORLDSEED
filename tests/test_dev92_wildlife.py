"""Exercise the actual directional strips used in the GPU and software renderers."""
import unittest

from worldseed.presentation.animal_models import ATLAS, BEARINGS, PLATES


class WildlifeAtlasTests(unittest.TestCase):
    def test_pose_content_and_silhouettes(self):
        import pygame as pg
        from tools.paint_wildlife import MOTIONS, STRIKES, STUDIES

        self.assertEqual(set(STRIKES.values()), set(MOTIONS))
        self.assertEqual(set(PLATES), {p.stem for p in STUDIES.glob("*.png")})
        for species in PLATES:
            sheet = pg.image.load(str(ATLAS / (species+".png")))
            self.assertEqual(sheet.get_size(), (24*128, len(BEARINGS)*96))
            stills = set()
            for row in range(len(BEARINGS)):
                with self.subTest(species=species, bearing=BEARINGS[row]):
                    poses = []
                    for frame in range(24):
                        cell = sheet.subsurface((128*frame, 96*row, 128, 96))
                        area = cell.get_bounding_rect()
                        self.assertGreater(min(area.left, area.top, 128-area.right), 0)
                        self.assertEqual(area.bottom, 96)
                        # Ignore the soft ground shadow and single stray hairs.
                        # A detached limb or antler breaks the silhouette.
                        mask = pg.mask.from_surface(cell, 80)
                        self.assertEqual(len(mask.connected_components(16)), 1, frame)
                        poses.append(pg.image.tobytes(cell, "RGBA"))
                    stills.add(poses[0])
                    self.assertEqual(len(set(poses[:4])), 4)
                    self.assertEqual(len(set(poses[4:12])), 8)
                    self.assertGreaterEqual(len(set(poses[12:])), 8)
            self.assertEqual(len(stills), len(BEARINGS), species)
