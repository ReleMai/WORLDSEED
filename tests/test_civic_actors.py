"""Worn layers and physical cues for the yard and council desk."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase

import pygame as pg

from worldseed.core.coords import WorldPos
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.civic_art import civic_surface
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.player_sprites import DIRECTIONS, HAIR, plate
from worldseed.presentation.work_motion import command_gesture, npc_posture
from worldseed.presentation.worldspace import WorldFoot
from worldseed.sim.commands import YardSupplyCommand
from worldseed.systems.appearance import default_appearance, starting_gear, valid_appearance


def rgba(s):
    return pg.image.tobytes(s,'RGBA')


class CivicActors(TestCase):
    def test_equipment_and_hair_are_fitted_in_every_direction(self):
        for sex in ('male','female'):
            look = custom_look(sex,default_appearance(),starting_gear('village'))
            for col,direction in enumerate(DIRECTIONS):
                for layer in ('town_linen','dune_mail'):
                    poses = set()
                    for row in range(9):
                        frame = plate(pg,sex,col,row,layer)
                        bounds = frame.get_bounding_rect()
                        self.assertGreater(bounds.width, 8)
                        self.assertGreaterEqual(bounds.top, 12)
                        self.assertLessEqual(bounds.bottom, 73)
                        poses.add(rgba(frame))
                    self.assertGreater(len(poses), 4)
                for row in (-1,0,3,7):
                    pose = Pose(*direction,'walk' if row>=0 else 'idle',row)
                    sprites = set()
                    for cut in HAIR:
                        self.assertTrue(valid_appearance(dict(default_appearance(),hair=cut)))
                        sprite = model_surface(pg,replace(look,pose=pose,hair=cut))
                        self.assertEqual(sprite.get_bounding_rect().bottom,96)
                        sprites.add(rgba(sprite))
                    self.assertEqual(len(sprites),len(HAIR))
                    dressed = replace(look,gear=look.gear+(('body','core:watch_mail'),),pose=pose)
                    self.assertNotEqual(rgba(model_surface(pg,dressed)),
                                        rgba(model_surface(pg,replace(dressed,dune_mail=True))))

    def test_performers_are_animated_and_respond_to_real_cues(self):
        post = WorldPos(2,1,0)
        sim = Box(settlement_physicalization=Box(drill_posts={'town':(post,)},
                  piece_def_at=lambda pos: Box(id='core:training_dummy')))
        actor = Box(tasks=[dict(kind='perform',action='guard')],x=1,y=1,z=0,settlement_id='town')
        swing = npc_posture(sim,actor,Pose(),'',500)
        self.assertEqual(swing,Pose(1,0,'training_swing'))
        self.assertNotEqual(npc_posture(sim,actor,Pose(),'',1190),swing)
        actor.x=0
        self.assertNotEqual(npc_posture(sim,actor,Pose(),'',500),swing)
        self.assertEqual(npc_posture(sim,actor,Pose(action='dead'),'mayor_count',500).action,'dead')
        for sex in ('male','female'):
            base=replace(custom_look(sex,default_appearance(),{}),resident=True,player=False)
            for action in ('mayor_count','mayor_write'):
                self.assertEqual(npc_posture(sim,actor,Pose(),action,500).action,action)
            for pose in [Pose(0,1,'mayor_count'),Pose(0,1,'mayor_write')]+[
                    Pose(dx,dy,'training_swing') for dx,dy in DIRECTIONS[::2]]:
                frames = [model_surface(pg,replace(base,pose=replace(pose,phase=i))) for i in range(8)]
                self.assertGreaterEqual(len(set(map(rgba,frames))),5)
                self.assertEqual({f.get_bounding_rect().bottom for f in frames},{96})
                if pose.action == 'training_swing':
                    dune = replace(base,gear=(('body','core:watch_mail'),),dune_mail=True)
                    swings = [model_surface(pg,replace(dune,pose=replace(pose,phase=i))) for i in range(8)]
                    self.assertGreaterEqual(len(set(map(rgba,swings))),5)
                    self.assertTrue(all(rgba(a) != rgba(b) for a,b in zip(swings,frames)))

    def test_dummy_reacts_only_to_visible_adjacent_strikes(self):
        look=custom_look('male',default_appearance(),{})
        dummy=Box(content_id='core:training_dummy',foot=WorldFoot(2.5,1.99),uid='post')
        source=civic_surface(pg,dummy.content_id)
        bounds=(40,40,104,128)
        cmd=SpriteCommand('object:post','dummy',1,rgba(source),64,88,bounds,(bounds,))
        scene=Box(viewer=WorldFoot(1.5,1.5),viewer_look=look,actors=(),objects=(dummy,),
                  current_cells={dummy.foot.cell})
        motion=LocalMotion()
        motion.capture(scene,(cmd,),100,None,0,materials=GpuMaterialSource(pg))
        cue=command_gesture(YardSupplyCommand(1,WorldPos(2,1,0),dummy.content_id),(1,1,0))
        strike=cue.pose(Pose(),5)
        self.assertEqual(strike,Pose(1,0,'training_swing',5))
        hit=motion.animate((cmd,),0,strike)[0]
        self.assertNotEqual(hit.rgba,cmd.rgba)
        self.assertEqual((hit.bounds,hit.clip_rects),(bounds,(bounds,)))
        self.assertEqual(motion.animate((cmd,),0,replace(strike,dx=-1)),(cmd,))
        self.assertEqual(motion.animate((cmd,),0,strike,reduced=True),(cmd,))
        scene.current_cells.clear()
        motion.capture(scene,(cmd,),100,None,0,materials=GpuMaterialSource(pg))
        self.assertEqual(motion.animate((cmd,),0,strike),(cmd,))
