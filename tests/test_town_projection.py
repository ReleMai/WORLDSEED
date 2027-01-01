"""Exterior pan, public terrain reuse, furniture contents and approach geometry."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase, skipUnless

from tests.test_gpu_ground_materials import Materials
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.presentation.gl_worldspace import SpriteCommand, remembered_sprite
from worldseed.presentation.gpu_ground import prepare_ground
from worldseed.presentation.gpu_scene_bridge import GPUPreparedFrame, cell_bounds
from worldseed.presentation.scroll_ground import padded_camera, pan_frame
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems import furniture_storage as storage
from worldseed.systems.foot_collision import footprint
from worldseed.ui.pygame_terminal import PygameTerminal


class TownProjectionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_pan_and_cache_match_fresh_geometry_and_recheck_sight(self):
        camera = WorldCamera(WorldFoot(-2.18,1.75), 640, 480, 32)
        base = padded_camera(camera)
        self.assertEqual(base, padded_camera(replace(camera,center=WorldFoot(-2.9,1.2))))
        left,top,right,bottom = bounds = cell_bounds(base)
        terrain = {(x,y,0):"core:grass" for x in range(left,right) for y in range(top,bottom)}
        materials = Materials()
        materials.ground_frame = materials.ground_tiles = None
        visible = {camera.center.cell}

        def project(bank):
            return prepare_ground(base,terrain,visible,set(terrain)-visible,bank,
                self.registry.terrains,bounds,show_player=True,show_memory=True)[0]

        ground = project(materials)
        live, layer = pan_frame(GPUPreparedFrame(ground,(),0,1),camera,base,materials)
        self.assertEqual(len(live),1)
        self.assertEqual(len(layer[0]),len(ground)-1)
        self.assertTrue(all(c.remembered for c in layer[0]))
        origin = next(c for c in ground if not c.remembered).bounds
        self.assertEqual(live[0].bounds[:2], (origin[0]-layer[-2],origin[1]-layer[-1]))
        # Reveal a neighbor and replace a cell without a camera or clock change.
        visible.add((-2,1,0))
        terrain[-2,1,0] = "core:sand"
        del terrain[-1,1,0]
        changed = project(materials)
        self.assertEqual(changed,project(Materials()))
        live,updated = pan_frame(GPUPreparedFrame(changed,(),0,2),camera,base,materials)
        self.assertIsNot(layer[0],updated[0])
        self.assertEqual(len(live),2)
        self.assertFalse(any(c.ground.cell == (-1,1) for c in updated[0]))

    def test_memory_snapshot_strips_live_effects_without_changing_source(self):
        rect = (1.,2.,5.,6.)
        c = SpriteCommand('feature:1','one',1,b"1234",1,1,rect,(rect,),sway_px=1.,
                          precipitation_cover=True,fade_radius=3.,local_alpha=.6)
        expected = replace(c, visual_id='memory:feature:1', remembered=True,
                           sway_px=0., precipitation_cover=False, opacity=.62,fade_radius=0.,local_alpha=1.)
        self.assertEqual(remembered_sprite(c,None),expected)
        self.assertFalse(c.remembered)
        self.assertIsNone(padded_camera(WorldCamera(WorldFoot(.5,.5),3840,2160,80)))

    def test_all_furniture_goods_exist_and_open_surfaces_are_unlatched(self):
        for name,row in storage.catalog().items():
            with self.subTest(piece=name):
                self.assertTrue(row['supplies'])
                self.assertFalse(set(row['supplies'])-self.registry.items.keys())
        store=SimpleNamespace(uid='furniture-storage:test',interior_furniture_uid='bar',
                              profile_id='core:tabletop',lock_level=40)
        self.assertFalse(storage.lockable(store))
        store.profile_id='core:grain_bin'
        store.lock_level=0
        self.assertFalse(storage.lockable(store))
        store.profile_id='core:household_chest'
        store.lock_level=15
        self.assertTrue(storage.lockable(store))

    def test_outer_edges_recess_and_shared_walls_and_real_door_stay_solid(self):
        shell=SimpleNamespace(entrance=(0,0), footprint=((0,0),(1,0)))
        sim=SimpleNamespace(settlement_physicalization=SimpleNamespace(shell_at=lambda _:shell))
        self.assertEqual(footprint(sim,WorldPos(0,0,0)),(0,0,1,1))
        left,top,right,bottom=footprint(sim,WorldPos(1,0,0))
        self.assertEqual(left,0)
        self.assertGreater(top,0)
        self.assertLess(max(right,bottom),1)

    @skipUnless(PygameTerminal.available(), "pygame-ce required")
    def test_two_title_scenes_move_and_respect_still_frame(self):
        import pygame as pg
        from worldseed.ui.title_parallax import TitleParallax
        from worldseed.presentation.regional_art import plate
        from worldseed.systems.settlement_regions import STYLES
        scene=TitleParallax(pg)
        screen=pg.Surface((640,360))
        def pixels(t,port,still=False):
            scene.paint(screen,t,harbor=port,still=still)
            return pg.image.tobytes(screen,"RGB")
        self.assertNotEqual(pixels(0,False),pixels(0,True))
        for port in (True,False):
            self.assertNotEqual(pixels(0,port),pixels(3000,port))
            self.assertEqual(pixels(0,port),pixels(3000,port,True))
        shapes = {pg.image.tobytes(plate(pg,style,index),"RGBA") for style in STYLES for index in range(4)}
        self.assertEqual(len(shapes),12)
