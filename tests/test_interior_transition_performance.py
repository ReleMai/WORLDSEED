"""Performance contracts for room entry, first draw and indoor movement."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from worldseed.presentation.gpu_interiors import InteriorTile, PreparedInterior, prepare_interior_frame
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.interior_textures import ASSETS, MAX_EDGE, packed_pixels
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems import interior_visibility as visibility
from worldseed.systems.illumination import LightSource
from worldseed.systems.interior_state import InteriorPlan, InteriorRect


class IndoorTransitionTests(TestCase):
    def test_viewport_reuses_the_simulation_fan_and_clips_exactly(self):
        plan = InteriorPlan('interior:a','a','door',1,2,0,10000,8000,
                            walls=[InteriorRect(4300,1800,80,5100)])
        args = plan,2400,3450,720,47000,(LightSource(1700,2100,3600,50000),)
        viewport = 1400,1250,6900,5140
        full = visibility.visible_floor_rects(*args)
        with patch.object(visibility,'_trusted_rect_visible',side_effect=AssertionError('repeated visibility')):
            actual = visibility.visible_floor_rects(*args,viewport=viewport)
        expected = tuple((a,b,c,d) for a,b,c,d in full if c>1400 and a<6900 and b<5140 and d>1250)
        self.assertTrue(actual)
        self.assertLess(len(actual),len(full))
        self.assertEqual(expected,actual)

    def test_capped_viewport_still_prioritizes_its_own_fragments(self):
        plan = InteriorPlan('interior:a','a','door',1,2,0,8500,8500)
        viewport = 6500,3000,8000,5000
        visibility._visible_floor_rects.cache_clear()
        self.addCleanup(visibility._visible_floor_rects.cache_clear)
        with patch.object(visibility,'MAX_SIGHT_RECTS',8):
            actual = visibility.visible_floor_rects(plan,4000,4000,720,50000,viewport=viewport)
            expected = visibility._visible_floor_rects(8500,8500,(),4000,4000,50000,(),viewport)
        self.assertEqual(len(actual),8)
        self.assertEqual(actual,expected)

    def test_floor_fragments_share_a_texture_lookup_but_keep_exact_holes(self):
        room='Common room'
        tiles=tuple(InteriorTile((x,0,x+125,125),51000,room) for x in (0,250,500))
        scene=PreparedInterior('interior:a','Home','house','','',0,1,tiles,(),(),())
        foot=WorldFoot(.25,.25,0)
        camera=WorldCamera(foot,640,480,40)
        materials=Mock()
        materials._visuals.interior_materials.return_value=('floor','wall')
        materials.interior.return_value=('floor',1,b'\xff'*4,1,1)
        materials.player.return_value=None
        frame=prepare_interior_frame(scene,camera,foot,materials,show_explored_memory=False)
        self.assertEqual(materials.interior.call_count,1)
        self.assertEqual(len(frame.ground),2)
        self.assertEqual(len(frame.ground[0].clip_rects),2)
        left,right=frame.ground[0].clip_rects
        self.assertLess(left[2],right[0])
        self.assertIsNone(scene.hit_test(.20,.05))

    def test_first_material_load_uses_the_shipped_pack_and_retains_asset_identity(self):
        pg=Mock()
        pg.image.load.side_effect=AssertionError('decoded a full-size source on first entry')
        materials=GpuMaterialSource(pg)
        for relative in ('interiors/dev52/floor_pine.png','buildings/dev51/door_open.png'):
            path=ASSETS/'sprites'/relative
            indoor=relative.startswith('buildings/')
            source=materials.asset(path,indoor_copy=indoor)
            self.assertIn(str(path),source[0])
            self.assertEqual(len(source[2]),source[3]*source[4]*4)
            self.assertEqual(max(source[3:]),MAX_EDGE)
            self.assertIs(source,materials.asset(path,indoor_copy=indoor))

    def test_changed_art_or_a_missing_bundle_cannot_reuse_stale_pixels(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'floor_pine.png'
            path.write_bytes(b'changed mod artwork')
            self.assertIsNone(packed_pixels(path))
            archive=Path(folder)/'cache.zip'
            self.assertIsNone(packed_pixels(path,archive))
            archive.write_bytes(b'not a valid archive')
            self.assertIsNone(packed_pixels(path,archive))
