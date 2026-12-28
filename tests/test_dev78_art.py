"""Movement direction, eight-way wildlife and room finish read-model checks."""
from dataclasses import replace
from hashlib import blake2b
from types import SimpleNamespace as Box
from unittest import TestCase,skipUnless
from unittest.mock import patch

try:
    import pygame as pg
except ImportError:
    pg=None

from worldseed.presentation.actor_poses import Gait,Pose
from worldseed.presentation.animal_models import PLATES,AnimalLook,animal_look,animal_surface
from worldseed.presentation.character_models import player_look
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.fixture_art import fixture_source
from worldseed.presentation.interior_finishes import interior_camera,door_source
from worldseed.presentation.live_gpu_scene import capture_live_scene
from worldseed.presentation.worldspace import WorldCamera,WorldFoot
from worldseed.presentation.visuals import VisualRegistry
from worldseed.systems.free_movement import update_npcs_free,update_player_free
from worldseed.systems.interior_furnishing import furnishing_catalog
from worldseed.systems.interiors import InteriorSystem
from worldseed.systems.state import NPCState


class HeadingTests(TestCase):
    def test_stationary_indoor_player_keeps_last_accepted_heading(self):
        from tests.test_gpu_interiors import GPUInteriorContracts
        sim,plan,actor,actors=GPUInteriorContracts().fixture()
        sim.state.interiors={plan.uid:plan}
        sim.state.interior_actors=dict(actors)
        sim.state.player_facing_dx,sim.state.player_facing_dy=1,0
        sim.interiors=InteriorSystem(sim)
        self.assertEqual(sim.interiors.move_player(-1,0),'')
        after=actor.x
        self.assertLess(after,2500)
        self.assertEqual(player_look(sim.state).pose,Pose(-1,0))
        with patch('worldseed.systems.interiors.move_actor',return_value=False):
            sim.interiors.move_player(1,0)
        self.assertEqual(player_look(sim.state).pose,Pose(-1,0))
        self.assertEqual(actor.x,after)

    def test_diagonal_crossing_and_npc_arrival_do_not_turn_actor_around(self):
        from tests.test_free_movement import _PlayerSim,_NpcController
        sim=_PlayerSim()
        sim.state.player_fx,sim.state.player_fy=.05,.05
        crossing=sim.try_free_movement_step
        def step(dx,dy,**kwargs):
            sim.state.player_facing_dx,sim.state.player_facing_dy=dx,dy
            return crossing(dx,dy,**kwargs)
        sim.try_free_movement_step=step
        self.assertTrue(update_player_free(sim,.1,-1,-1,False))
        self.assertEqual(player_look(sim.state).pose,Pose(-1,-1))
        npc=NPCState('one','Mira',33,'farmer',[],1,0,0,'','',facing_dx=1,facing_dy=0,
            tasks=[{'kind':'move','x':0,'y':0,'z':0,'_local_path':[[0,0]]}])
        sim=Box(state=Box(npcs={'one':npc},interior_actors={}),npcs=_NpcController(),clock=Box(minute=400))
        for _ in range(10):
            update_npcs_free(sim,.1)
        self.assertFalse(npc.tasks)
        self.assertEqual((npc.facing_dx,npc.facing_dy),(-1,0))

    def test_grid_step_animates_then_settles_and_drops_its_track(self):
        gait=Gait()
        gait.sample(0,[('hen',WorldFoot(4.5,3.5),Pose(1,0),False)],0)
        gait.sample(0,[('hen',WorldFoot(3.5,3.5),Pose(-1,0),False)],1.)
        frames=[gait.pose('hen',Pose(-1,0),1.01+i*.05) for i in range(8)]
        self.assertEqual([f.phase for f in frames],list(range(8)))
        self.assertTrue(all(f.dx==-1 and not f.dy and f.action=='walk' for f in frames))
        self.assertEqual(gait.pose('hen',Pose(-1,0),1.5),Pose(-1,0))
        gait.sample(0,[],1.6)
        self.assertFalse(gait.rows)

    def test_indoor_camera_uses_the_same_inverse_and_keeps_entrance_visible(self):
        viewer=WorldFoot(13,17.3)
        plan=Box(width=26000,height=18000)
        camera=interior_camera(WorldCamera(viewer,1254,677,28),plan,28)
        self.assertEqual(camera.center,viewer)
        self.assertGreater(camera.anchor_y,.5)
        x,y=camera.to_screen(viewer)
        self.assertTrue(0<x<camera.width_px and 0<y<camera.height_px)
        self.assertAlmostEqual(camera.to_world(x,y).y,viewer.y)


@skipUnless(pg,'requires pygame')
class ArtTests(TestCase):
    def test_local_motion_animates_a_livestock_step_and_shadow_on_idle_frames(self):
        from worldseed.presentation.gl_worldspace import SpriteCommand
        from worldseed.presentation.local_motion import LocalMotion
        from worldseed.presentation.worldspace_adapter import PreparedActor
        motion=LocalMotion()
        source=GpuMaterialSource(pg)
        look=AnimalLook('chicken',1,Pose(-1,-1))
        def scene(pos):
            hen=PreparedActor('creature:hen','core:chicken',pos,True,look=look)
            return Box(actors=(hen,),viewer=WorldFoot(.5,.5),current_cells={pos.cell})
        body=SpriteCommand('actor:creature:hen',*source.character(look),
                           (10,20,80,90),((30,54,60,90),))
        cast=replace(body,visual_id='sun-shadow:cast:actor:creature:hen',bounds=(15,85,70,88))
        motion.capture(scene(WorldFoot(3.5,3.5)),(),100,None,0.,materials=source)
        motion.capture(scene(WorldFoot(2.5,2.5)),(body,cast),100,None,1.,materials=source)
        observed=set()
        for i in range(8):
            actor,shadow=motion.animate((body,cast),1.01+i*.05)
            self.assertEqual(actor.texture_id,shadow.texture_id)
            self.assertEqual((body.bounds,cast.clip_rects),(actor.bounds,shadow.clip_rects))
            observed.add(actor.texture_id)
        self.assertEqual(len(observed),8)
        self.assertEqual(motion.animate((body,cast),1.5),(body,cast))

    def test_every_species_has_eight_distinct_frames_at_each_bearing(self):
        for species in PLATES:
            pixels=set()
            for dx,dy in ((0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1)):
                creature=Box(uid='one',species_id='core:'+species,facing_dx=dx,facing_dy=dy)
                self.assertEqual(animal_look(creature).pose,Pose(dx,dy))
                for phase in range(8):
                    look=AnimalLook(species,0,Pose(dx,dy,'walk',phase))
                    plate=animal_surface(pg,look)
                    bounds=plate.get_bounding_rect()
                    self.assertEqual(bounds.bottom,96,(look,bounds))
                    self.assertTrue(0<bounds.left<bounds.right<128 and bounds.top>0,(look,bounds))
                    pixels.add(blake2b(pg.image.tobytes(plate,'RGBA'),digest_size=16).digest())
            self.assertEqual(len(pixels),64,species)

    def test_all_furniture_uses_distinct_bounded_cutouts_without_painting_fallback(self):
        visuals=VisualRegistry.load_default()
        materials=GpuMaterialSource(pg)
        seen=set()
        with patch.object(materials,'asset',side_effect=AssertionError('legacy painting')):
            for uid in furnishing_catalog()['pieces']:
                source=fixture_source(materials,visuals,uid)
                self.assertIs(source,fixture_source(materials,visuals,uid))
                self.assertLessEqual(max(source[3:]),148)
                self.assertNotIn(source[2],seen,uid)
                seen.add(source[2])
                self.assertIn(0,source[2][3::4])
                self.assertIn(255,source[2][3::4])

    def test_floor_texels_preserve_half_metre_coordinates_and_threshold_uses_daylight(self):
        from tests.test_gpu_interiors import GPUInteriorContracts
        sample=GPUInteriorContracts()
        sim,plan,_,_=sample.fixture()
        before=plan.to_dict()
        snap=capture_live_scene(sim,sample.camera(sim))
        self.assertEqual(plan.to_dict(),before)
        materials=GpuMaterialSource(pg)
        def frame(ambient):
            scene=replace(snap.interior_scene,ambient=ambient)
            return replace(snap,interior_scene=scene).gpu_frame(materials=materials,registry=None,resource_style=None)
        day=frame(65000)
        night=frame(0)
        # Each three-metre plate contains 6 x 6 distinct half-metre samples.
        # Check the sampled pixels and exact world anchors, independent of
        # how many textures the renderer binds for a room.
        self.assertTrue(day.ground)
        patterns=set()
        for cmd in day.ground:
            x,y,u,v=cmd.bounds
            self.assertAlmostEqual(u-x,6*20+.02)
            self.assertAlmostEqual(v-y,6*20+.02)
            foot=snap.camera.to_world(x+.01,y+.01,ground_z=0)
            self.assertAlmostEqual(foot.x/3,round(foot.x/3))
            self.assertAlmostEqual(foot.y/3,round(foot.y/3))
            surface=pg.image.frombytes(cmd.rgba,(cmd.image_w,cmd.image_h),'RGBA')
            w,h=cmd.image_w//6,cmd.image_h//6
            for j in range(6):
                for i in range(6):
                    sample=surface.subsurface((i*w,j*h,w,h))
                    patterns.add(pg.image.tobytes(sample,'RGBA'))
            self.assertTrue(all(x<=a<c<=u and y<=b<d<=v for a,b,c,d in cmd.clip_rects))
        self.assertGreater(len(patterns),1)
        self.assertTrue(any(c.texture_id==door_source(pg)[0] for c in day.scenery))
        self.assertTrue(any(c.visual_id.startswith('interior-daylight:') for c in day.scenery))
        self.assertFalse(any(c.visual_id.startswith('interior-daylight:') for c in night.scenery))
        self.assertFalse(any('private' in c.visual_id for c in day.commands))
        self.assertEqual(before,plan.to_dict())
