"""Work cycles are local pictures of existing authority and never produce an action."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
from types import SimpleNamespace as Box
from unittest import TestCase, skipUnless
from unittest.mock import patch

try:
    import pygame as pg
except ImportError:
    pg = None

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.actor_poses import Gait, Pose
from worldseed.presentation.character_models import model_surface, npc_look, player_look
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.live_gpu_scene import capture_live_scene, player_foot
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.work_motion import CYCLES, command_gesture, progress_pose
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.sim.commands import (BuildCommand, CraftCommand, ExcavateShaftCommand,
    FishingCommand, GatherCommand, QuickSalvageCommand, RestCommand, TillCommand, WaitCommand)
from worldseed.systems.resources import FeatureView
from worldseed.systems.state import ActivityReservationState, NPCState, pos_key
from worldseed.ui.pygame_terminal import PygameTerminal


class WorkTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def fixture(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        fixture = build_fixture('camp',self.registry,Path(folder),width=640,height=480,zoom=28)
        self.addCleanup(fixture.close)
        return fixture

    def test_preharvest_target_and_tool_survive_departure_then_clear(self):
        if not PygameTerminal.available():
            self.skipTest('requires pygame')
        term = PygameTerminal(800,600)
        term._reduced_motion = False
        for resource, kind in (('core:oak_tree','chop'), ('core:surface_boulder','mine'),
                               ('core:mod_shrub','gather')):
            features = {(9,3,0):FeatureView(resource)}
            term._capture_work_targets((10,3,0),features,self.registry)
            features.clear()
            term._begin_action_progress(GatherCommand(1,-1,0),15)
            pose = term._gesture_pose(Pose())
            self.assertEqual(pose, Pose(-1,0,kind,0))
            term._action_progress_fraction = .2
            self.assertNotEqual(term._gesture_pose(Pose()),pose)
            term._end_action_progress()
            self.assertIsNone(term._gesture)
        self.assertEqual(command_gesture(GatherCommand(1),(5,0,-1)).action,'mine')

    def test_different_methods_and_timer_lengths_use_the_same_clock_fraction(self):
        for cmd,action in ((CraftCommand(1,'recipe'),'craft'), (QuickSalvageCommand(1,'kit'),'salvage'),
                           (ExcavateShaftCommand(1),'mine'), (BuildCommand(1,'wall'),'build'),
                           (RestCommand(1,60),'rest'), (WaitCommand(1,5),'wait'), (TillCommand(1),'till')):
            cue = command_gesture(cmd)
            self.assertEqual(cue.action,action)
            poses = [progress_pose(cue,Pose(),i/8,.4) for i in range(8)]
            self.assertEqual([p.phase for p in poses],list(range(8)))
            self.assertEqual({progress_pose(cue,Pose(),i/8,4,reduced=True).phase for i in range(8)},{4})
            for name in ('dead','downed','swim'):
                self.assertEqual(progress_pose(cue,Pose(action=name),.5,.6).action,name)
        for method,action in (('rod','fish'),('spear','spear'),('hand','handfish'),('net','net')):
            cue = command_gesture(FishingCommand(1,0,-1,method))
            self.assertEqual((cue.action,cue.facing),(action,(0,-1)))

    def test_worker_uses_only_active_current_task_and_never_reveals_hidden_actor(self):
        fixture = self.fixture()
        sim = fixture.sim
        p = sim.player_pos.moved(1,0)
        worker = NPCState('worker','Ada',31,'smith',[],p.x,p.y,0,'','')
        sim.state.npcs[worker.uid] = worker
        sim.npcs._index_npc(worker)
        row = ActivityReservationState('job',worker.uid,'','mine_extract','extract','','','fixture',
            p.x+1,p.y,0,p.x,p.y,0,sim.clock.minute,30)
        sim.state.activity_reservations[row.uid] = row
        job = dict(kind='activity',action='mine_extract',reservation_uid=row.uid)
        worker.tasks = [job]
        def pose():
            return npc_look(sim,worker,worker.uid).pose
        self.assertEqual(pose().action,'idle')
        row.status, row.started_minute = 'active', sim.clock.minute
        for name,action in (('mine_extract','mine'), ('fell_tree','chop'), ('smith_shape','craft'),
                            ('fishing','fish'), ('salvage_materials','salvage'), ('oven_duty','cook')):
            job['action'] = name
            self.assertEqual(pose(),Pose(1,0,action))
        worker.tasks.insert(0,dict(kind='move'))
        self.assertEqual(pose().action,'idle')
        worker.tasks.pop(0)
        row.metadata['space_id'] = 'workshop'
        self.assertEqual(pose().action,'idle')
        sim.state.interior_actors[worker.uid] = Box(space_id='workshop')
        self.assertEqual(pose().action,'cook')
        del sim.state.interior_actors[worker.uid]
        row.metadata.clear()
        row.status = 'completed'
        self.assertEqual(pose().action,'idle')
        row.status = 'active'
        camera = WorldCamera(player_foot(sim),640,480,28)
        before = fixture.authority_fingerprint()
        scene = capture_live_scene(sim,camera)
        self.assertEqual(next(a.look.pose.action for a in scene.actors if a.uid=='npc:worker'),'cook')
        self.assertEqual(before,fixture.authority_fingerprint())
        sim.visible_tiles_set.discard(pos_key(p.x,p.y,p.z))
        self.assertNotIn('npc:worker',{a.uid for a in capture_live_scene(sim,camera).actors})

    def test_routines_are_driven_by_current_task_instead_of_occupation(self):
        fixture = self.fixture()
        sim = fixture.sim
        worker = NPCState('worker','Ada',31,'smith',[],0,0,0,'','',goal='work')
        for task, expected in (({},'idle'),({'kind':'wait'},'wait'),({'kind':'social'},'talk'),
                               ({'kind':'perform','action':'hired_shift'},'work'),
                               ({'kind':'perform','action':'eat'},'eat')):
            worker.tasks = [task]
            self.assertEqual(npc_look(sim,worker,worker.uid).pose.action,expected)

    def test_swimming_follows_prepared_depth_and_crossing_authority(self):
        fixture = self.fixture()
        sim = fixture.sim
        p = sim.player_pos
        camera = WorldCamera(player_foot(sim),640,480,28)
        sim.world.set_terrain(p,'core:ocean_deep')
        before = fixture.authority_fingerprint()
        with patch.object(sim.world,'tile_at',side_effect=AssertionError('loaded a tile')):
            look = capture_live_scene(sim,camera).viewer_look
            self.assertEqual(look.pose.action,'swim')
            bridge = next(item for item in self.registry.structures.values()
                          if item.passable and 'bridge' in item.tags)
            from worldseed.presentation.work_motion import water_look
            with patch.object(sim.building,'structure_at',return_value=Box(structure_id=bridge.id)):
                self.assertEqual(water_look(sim,p,player_look(sim.state)).pose.action,'idle')
        self.assertEqual(before,fixture.authority_fingerprint())
        gait = Gait()
        for x,now in ((.5,0),(.8,.08),(.8,.25)):
            gait.sample(0,[('player',WorldFoot(x,.5),look.pose,True)],now)
            self.assertEqual(gait.pose('player',look.pose,now).action,'swim')


@skipUnless(pg,'requires pygame')
class WorkFrames(TestCase):
    def test_every_gesture_articulates_at_fixed_size_without_mutating_equipment(self):
        base = player_look(Box(player_readied_weapon='core:short_bow',
                               player_equipment={'body':'core:iron_lamellar_vest'}))
        distinct = set()
        for action in CYCLES:
            with self.subTest(action=action):
                frames = set()
                for phase in range(8):
                    image = model_surface(pg,replace(base,pose=Pose(1,0,action,phase)))
                    self.assertEqual(image.get_size(),(96,96))
                    self.assertEqual(image.get_bounding_rect().bottom,96)
                    frames.add(pg.image.tobytes(image,'RGBA'))
                self.assertGreaterEqual(len(frames),5)
                if action in ('swim','fish','craft','salvage','chop','mine'):
                    self.assertTrue(distinct.isdisjoint(frames))
                    distinct.update(frames)
        self.assertEqual(dict(base.gear)['hand'],'core:short_bow')

    def test_indoor_timer_and_worker_use_separate_cycles_without_moving_clips(self):
        materials = GpuMaterialSource(pg)
        base = player_look(Box())
        foot = WorldFoot(2.,3.)
        npc = replace(base,pose=Pose(1,0,'chop'))
        actor = Box(uid='npc:test',look=npc,foot=foot)
        inside = Box(space_id='shop',actors=(actor,))
        scene = Box(interior_scene=inside,viewer=foot,viewer_look=base)
        def body(uid,look):
            return SpriteCommand('interior-actor:'+uid,*materials.character(look),
                                 (0,0,96,96),((0,0,78,96),))
        initial = (body('player',base),body(actor.uid,npc))
        motion = LocalMotion()
        motion.capture(scene,initial,100,None,0.,materials=materials)
        cue = command_gesture(CraftCommand(1,'recipe'))
        frames = [motion.animate(initial,t,progress_pose(cue,base.pose,t,.64)) for t in (0,.2,.4)]
        self.assertTrue(motion.settle)
        for i,row in enumerate(initial):
            self.assertEqual(len({frame[i].texture_id for frame in frames}),3)
            for frame in frames:
                self.assertEqual((frame[i].bounds,frame[i].clip_rects),(row.bounds,row.clip_rects))
        self.assertEqual(motion.animate(initial,.5)[0],initial[0])
        inside.actors = ()
        motion.capture(scene,initial[:1],100,None,.6,materials=materials)
        self.assertEqual(set(motion.looks),{'interior-actor:player'})
