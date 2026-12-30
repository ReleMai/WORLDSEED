"""Live crops and frozen observation memories share the five growth frames."""
import unittest
from PIL import Image
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation import crop_art
from worldseed.presentation.gpu_objects import PreparedObject, object_geometry, object_source
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource, prepare_gpu_frame
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.state import CropPlot

try:
    import pygame
except ImportError:
    pygame = None


class CropArtTests(unittest.TestCase):
    def test_frames_match_all_core_crops_and_stage_thresholds(self):
        reg = ContentRegistry.load(DATA_DIR)
        self.assertEqual(set(crop_art.CROPS), set(reg.crops))
        with Image.open(crop_art.SHEET) as atlas:
            self.assertEqual(atlas.size, (160, 320))
            self.assertEqual(atlas.mode, "RGBA")
            for row, name in enumerate(crop_art.CROPS):
                target = reg.crops[name].growth_hours * 4
                seen = set()
                plot = CropPlot(name, 1, 1, 0, 0)
                for i, pct in enumerate((0, 12, 35, 70, 100)):
                    plot.growth = (pct * target + 99) // 100
                    plot.mature = i == 4
                    self.assertEqual(crop_art.art_variant(reg, plot), crop_art.FIRST_STAGE + i)
                    x, y = i*32, row*32
                    frame = atlas.crop((x, y, x+32, y+32))
                    self.assertEqual(frame.getchannel("A").getextrema(), (0, 255))
                    self.assertNotIn(frame.tobytes(), seen)
                    seen.add(frame.tobytes())

    @unittest.skipUnless(pygame, "pygame optional")
    def test_only_live_emerged_crops_move_and_gpu_uses_exact_frame(self):
        materials = GpuMaterialSource(pygame)
        foot = WorldFoot(.5, .9)
        seen = frozenset([foot.cell])
        for i in range(5):
            row = PreparedObject("field", "crop", "core:flax", foot, *object_geometry("crop"),
                                 variant=crop_art.FIRST_STAGE + i)
            surface = crop_art.sprite(pygame, row.content_id, row.variant)
            self.assertEqual(object_source(materials, row)[2], pygame.image.tobytes(surface, 'RGBA'))
            for visible in (True, False):
                frame = prepare_gpu_frame(camera=WorldCamera(foot,160,160,48), terrain_by={foot.cell: "core:grass"},
                    resource_by={}, resource_defs={}, resource_style=lambda _: {},
                    visible_cells=seen if visible else frozenset(), discovered_cells=seen, viewer=foot,
                    objects=(row,) if visible else (), remembered_objects=() if visible else (row,),
                    materials=materials, show_player=False)
                plant = next(c for c in frame.scenery if 'field' in c.visual_id)
                left, top, right, bottom = plant.bounds
                self.assertAlmostEqual((right - left) / 48, .8)
                self.assertAlmostEqual((bottom - top) / 48, .8)
                self.assertEqual(plant.sway_px > 0, visible and i > 0)
