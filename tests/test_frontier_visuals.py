"""Appearance follows public site and custody records without creating interactions."""
from copy import deepcopy
from types import SimpleNamespace as Box
from unittest import TestCase, skipIf

from worldseed.presentation import cell_gates, portal_art
from worldseed.systems.frontier_sites import SITES
from worldseed.systems.interior_state import InteriorRect

try:
    import pygame as pg
except ImportError:
    pg = None


class FrontierVisualTests(TestCase):
    def test_bars_follow_actual_gap_and_occupancy_read_only(self):
        for function in ("prison","stockade"):
            rooms = (Box(name="Cell A",uid="a",rect=InteriorRect(0,0,3000,4000)),
                     Box(name="Cell B",uid="b",rect=InteriorRect(7000,0,3000,4000)))
            walls = [InteriorRect(x-50,y,100,1500) for y in (0,2500) for x in (3000,7000)]
            plan = Box(function=function,width=10000,building_id="gaol",rooms=rooms,walls=walls)
            captives = {"player":{"site":function, "room":"a"}}
            district = {"sites":{function:"gaol"},"captives":captives}
            sim = Box(settlement_physicalization=Box(active_settlement_ids=("town",)),
                      state=Box(frontier={"town":district}))
            before = deepcopy(sim.state)
            self.assertEqual(cell_gates.visible(sim,plan,lambda x,y:False),())
            self.assertEqual(cell_gates.visible(sim,plan,lambda x,y:True),
                             (("a",(2655,1500,3345,2500),True),("b",(6655,1500,7345,2500),False)))
            self.assertEqual(sim.state,before)
            captives.clear()
            self.assertFalse(cell_gates.visible(sim,plan,lambda x,y:x<5000)[0][-1])

    @skipIf(pg is None,"requires graphics")
    def test_frontier_catalog_assets_match_modular_door_geometry(self):
        from tools.render_frontier_assets import frontage, ROOT, catalog_frontage
        from worldseed.ui.exterior_view import _anchor_catalog
        catalog = _anchor_catalog()
        for site in SITES:
            with self.subTest(site=site):
                shell = frontage(site)
                preview = pg.image.load(str(ROOT/'frontier'/(site+'.png')))
                canvas = preview.get_size()
                anchor = catalog["assets"][site]["door_rect"]
                pixels = tuple(round(n*axis/catalog["units"]) for n,axis in zip(anchor,canvas*2))
                layout = portal_art.door_layout(shell,shell.entrance)
                self.assertEqual(pixels,tuple(round(n*axis) for n,axis in zip(layout,canvas*2)))
                self.assertEqual(pg.image.tobytes(preview,'RGBA'),pg.image.tobytes(catalog_frontage(pg,shell),'RGBA'))
                mat = portal_art.material_for(site)
                shut = portal_art.leaf(pg,mat,0)
                opened = portal_art.leaf(pg,mat,portal_art.FRAMES)
                self.assertEqual(shut.get_size(),opened.get_size())
                self.assertNotEqual(pg.image.tobytes(shut,"RGBA"),pg.image.tobytes(opened,"RGBA"))

    @skipIf(pg is None,"requires graphics")
    def test_bandits_plant_boots_and_change_stride_on_the_shared_rig(self):
        from dataclasses import replace
        from tools.render_frontier_assets import raider
        from worldseed.presentation.character_models import npc_look, model_surface
        from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
        from worldseed.presentation.actor_poses import Pose
        sim = Box(seed=b'outlaw-preview')
        for index in range(20):
            npc = raider(index)
            look = npc_look(sim,npc,npc.uid)
            still = model_surface(pg,look)
            gpu = GpuMaterialSource(pg).character(look)
            self.assertEqual(gpu[2],pg.image.tobytes(still,'RGBA'))
            npc.equipment.clear()
            stripped = npc_look(sim,npc,npc.uid)
            self.assertFalse(stripped.gear)
            self.assertNotEqual(gpu[2],pg.image.tobytes(model_surface(pg,stripped),'RGBA'))
            box = still.get_bounding_rect()
            self.assertEqual(box.bottom,96)
            self.assertGreater(box.height,50)
            self.assertLessEqual(box.width,92)
            def step(i):
                image=model_surface(pg,replace(look,pose=Pose(1,0,'walk',i)))
                return pg.image.tobytes(image.subsurface((0,65,96,31)),'RGBA')
            self.assertNotEqual(step(0),step(2),npc.occupation)

    @skipIf(pg is None,"requires graphics")
    def test_uniform_tracks_dyed_equipment_without_rerolling_a_face(self):
        from tools.render_frontier_assets import raider
        from worldseed.presentation.character_models import npc_look
        from worldseed.presentation.portraits import npc_portrait, PortraitComposer
        npc=raider(13)
        npc.backstory={'uniform':'coat'}
        coat=Box(condition=1,owner=npc.uid,base_item=npc.equipment['body'],components={'body':{'livery':'league'}})
        sim=Box(seed=b'portrait',state=Box(artifacts={'coat':coat}))
        a=npc_portrait(sim,npc)
        self.assertEqual(npc_look(sim,npc,npc.uid).uniform,a.uniform)
        coat.components['body']['livery']='company'
        b=npc_portrait(sim,npc)
        self.assertEqual(a.facial_identity,b.facial_identity)
        self.assertNotEqual(a.uniform.facing,b.uniform.facing)
        composer=PortraitComposer(conversation=True)
        self.assertNotEqual(pg.image.tobytes(composer.render(a),'RGBA'),
                            pg.image.tobytes(composer.render(b),'RGBA'))
