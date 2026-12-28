"""Door alignment, animated fog, surveyed weather and layered right clicks."""
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests import test_world_context_actions as context
from tests.test_dev87_interior import cutaway, sprite
from tests.test_ui_rc2 import _fake_term
from worldseed import app
from worldseed.presentation.gl_atmosphere import AtmosphereFrame
from worldseed.presentation.interior_finishes import door_bounds, door_source
from worldseed.presentation.live_gpu_scene import LiveGpuSnapshot
from worldseed.presentation.room_entry import begin_entry, DURATION
from worldseed.presentation.room_mist import veil_room, begin_exit, EXIT_TIME
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.ground_floor import FloorSpace
from worldseed.systems.resources import FeatureView
from worldseed.systems.state import GroundPile, pos_key
from worldseed.ui.scene_targets import world_layers


class Crossing(TestCase):
    def test_yard_block_has_a_real_stump_and_axe_in_both_render_paths(self):
        import pygame as pg
        from worldseed.presentation.gpu_objects import object_source,PreparedObject
        from worldseed.presentation.fixture_art import fixture_source
        block=PreparedObject('stump','settlement_piece','core:chopping_block_piece',
                             WorldFoot(1,1,0),tags=('yard','station','chopping_block'))
        materials=NS(pg=pg,_visuals=object(),_read=lambda key,fn:fn())
        exterior=object_source(materials,block)
        interior=fixture_source(materials,None,block.content_id)
        self.assertIn('yard',exterior[0])
        self.assertIn('chopping_block',interior[0])
        image=pg.image.frombytes(exterior[2],exterior[3:],'RGBA')
        # The axe handle rises above the stump. Its round log base has
        # mass across the center, with no square background.
        self.assertGreater(image.get_at((83,10)).a,200)
        self.assertGreater(image.get_at((41,62)).a,200)
        self.assertEqual(image.get_at((1,2)).a,0)

    def test_mist_only_covers_street_and_exit_never_uses_departed_npcs(self):
        from pygame import Rect
        outside,inside=cutaway()
        outside=LiveGpuSnapshot(outside.camera,outside.viewer,(),(),(),frozenset(),frozenset(),(),(),0,'spring')
        inside=replace(outside,**vars(inside))
        rect=Rect(0,0,1254,777)
        bounds=(50.,50.,130.,130.)
        street=sprite('memory:street',bounds)
        floor=sprite('interior-cutaway',bounds)
        actor=sprite('interior-actor:npc',bounds)
        player=sprite('interior-actor:player',bounds)
        commands=(street,floor,actor,player)
        entry=begin_entry(outside,inside,0.)
        phases=[]
        for now in (0.,.25,.4,DURATION):
            frame=entry.frame(inside,rect,now)
            if frame:
                frame,rows=frame.pan_from_street(commands)
                rows=frame.transform(rows)
            else:
                rows=commands
            result=veil_room(rows,rect,frame)
            self.assertEqual(result[:1]+result[2:],rows)
            self.assertEqual(result[1].visual_id,'street-mist')
            phases.append(result[1].opacity)
        self.assertEqual(phases[0],0.)
        self.assertEqual(phases[-1],1.)
        self.assertEqual(phases,sorted(set(phases)))
        exit=begin_exit(inside,commands,rect,1.)
        self.assertFalse(exit.active(rect,1.+EXIT_TIME))
        self.assertFalse(exit.active(rect.move(8,0),1.))
        fx=AtmosphereFrame(650,sun=.75,rain=.5,cloud=.9,outdoors=True)
        early,late=[exit.transition((street,),outside,rect,now,fx) for now in (1.01,1.4)]
        self.assertTrue(all(cmd.visual_id!=actor.visual_id for cmd in early[0]))
        self.assertGreater(early[1].interior_fade,late[1].interior_fade)
        self.assertLess(early[1].rain,late[1].rain)
        self.assertEqual(exit.transition((street,),outside,rect,2.,fx),((street,),fx))

    def test_sill_aligns_with_wall_and_can_face_each_door_direction(self):
        import pygame as pg
        keys=set()
        for orientation,(dx,dy) in enumerate(((0,1),(-1,0),(0,-1),(1,0))):
            shell=NS(building_form='log_cabin_test',orientation=orientation,
                     door_uids=('door',),entrances=((1+dx,1+dy),))
            camera=NS(space=FloorSpace(0,0,.0005,.0005,shell))
            row=NS(uid='door',bounds=(2.5,2.3,3.5,3.2))
            side,(l,t,r,b)=door_bounds(camera,row)
            self.assertEqual(side,(dx,dy))
            self.assertAlmostEqual(min(l,t,6-r,6-b),.18)
            key,_,_,w,h=door_source(pg,side)
            self.assertEqual(w>h,dy!=0)
            self.assertEqual(r-l>b-t,dy!=0)
            keys.add(key)
        self.assertEqual(len(keys),4)


class ClickThrough(TestCase):
    setUpClass=classmethod(context.ContextActionTests.setUpClass.__func__)
    setUp=context.ContextActionTests.setUp

    def test_lost_sight_of_secondary_layer_cancels_in_place(self):
        sim=self.sim
        root=self.origin.moved(1,0)
        item=self.origin.moved(0,-1)
        key=pos_key(item.x,item.y,item.z)
        pile=GroundPile(item.x,item.y,0,{'core:stone':3})
        sim.state.ground_piles[key]=pile
        term=_fake_term([])
        term._context_cells=((item.x,item.y,0),)
        def vanish(term,title,rows,**kwargs):
            sim.visible_tiles_set.remove(key)
            return next(k for k,label in rows if k.startswith('layer:') and '×3' in label)
        with patch.object(app,'_select',side_effect=vanish):
            message=app._world_context_menu(self.ctx,term,root)
        self.assertIn('sight',message)
        self.assertEqual(pile.items,{'core:stone':3})

    def test_pickup_at_another_height_keeps_the_willow_and_remaining_stacks(self):
        sim=self.sim
        root=self.origin.moved(1,0)
        item=self.origin.moved(0,-1)
        key=pos_key(item.x,item.y,item.z)
        pile=GroundPile(item.x,item.y,0,{'core:stone':3,'core:wood':2})
        sim.state.ground_piles[key]=pile
        sim.resources._base_feature=lambda p,*a,**kw:'core:willow_tree' if p==root else None
        sim.resources.prepared_feature_at=sim.resources.feature_at
        term=_fake_term([])
        term._context_cells=((item.x,item.y,0),)
        old=self.inv.count('core:stone')
        def select(term,title,rows,**kwargs):
            self.assertIn('Willow',dict(rows)['gather'])
            return next(k for k,label in rows if k.startswith('layer:') and '×3' in label)
        with patch.object(app,'_select',side_effect=select) as menu:
            app._world_context_menu(self.ctx,term,root)
        menu.assert_called_once()
        self.assertEqual(self.inv.count('core:stone'),old+3)
        self.assertEqual(pile.items,{'core:wood':2})
        self.assertEqual(term._context_cells,())

    def test_crown_pick_respects_each_layer_and_visibility(self):
        from pygame import Rect
        root,patch_cell=(925,-638,0),(925,-639,0)
        view=NS(camera=WorldCamera(WorldFoot(925.5,-638.5,0),100,100,40),
                current_cells={root,patch_cell},objects=(),
                resources=((root,FeatureView('core:willow_tree')),
                           (patch_cell,FeatureView('core:salvage_patch_sedge_root_mat'))))
        crown=sprite('feature:0:925:-638:core:willow_tree:mature:crown',(20,0,80,65))
        ctx={'used':Rect(0,0,100,100)}
        def layers(command):
            return world_layers(view,(command,),ctx,(46,44))
        self.assertEqual(layers(crown),(patch_cell,root))
        self.assertEqual(layers(replace(crown,remembered=True)),(patch_cell,))
        self.assertEqual(layers(replace(crown,clip_rects=((10,0,20,30),))),(patch_cell,))
        view.current_cells.remove(patch_cell)
        self.assertEqual(layers(crown),(root,))


class Weather(TestCase):
    def test_chart_moves_clouds_and_rain_with_no_fresh_weather_queries(self):
        import pygame as pg
        from worldseed.ui.atlas_weather import weather_ink
        survey=NS(view=NS(left=-5,top=-5,span=11,height=11),
                  observations={(0,0):(0,0,dict(cloud_cover=80,rain=6,wind_dx=904,wind_speed=70))})
        screen=pg.Surface((240,160))
        def frame(tick):
            screen.fill((0,0,0))
            weather_ink(pg,screen,survey,screen.get_rect(),tick)
            return pg.image.tobytes(screen,'RGB')
        wet=frame(540)
        self.assertTrue(wet==frame(540))
        self.assertTrue(wet!=frame(830))
        survey.observations[0,0][2]['rain']=0
        self.assertTrue(wet!=frame(540))
        self.assertTrue(frame(540)!=frame(2320))
        survey.observations.clear()
        self.assertFalse(any(frame(540)))
