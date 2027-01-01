"""Real commitments drive short-lived pictures without another clock step."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import Mock, patch

import pygame as pg

from tests.test_homestead_safety import prepared_engine
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import player_look
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.screen_actors import posed_actors
from worldseed.presentation.work_motion import instant_poses, npc_posture
from worldseed.presentation.worldspace import WorldFoot
from worldseed.sim.commands import CompanionCommand, IntroduceNPCCommand
from worldseed.systems import tavern_rounds
from worldseed.systems.state import GraveState, HouseholdState, LivingWorldState, NPCState
from worldseed.ui.pygame_terminal import PygameTerminal


def resident(uid):
    return NPCState(uid, 'Iris', 30, 'hunter', [], 10, 9, 0, '', '')


class InstantMotion(TestCase):
    def test_ground_pickup_uses_one_short_gesture_on_delivery_only(self):
        from worldseed.systems.state import GroundPile, pos_key
        from worldseed.sim.commands import PickupCommand
        sim,_ = prepared_engine(self)
        sim.state.ground_piles[pos_key(10,9,0)] = GroundPile(10,9,0,{"core:wood":2})
        term = Box(pg=pg,_reduced_motion=False)
        sim._instant_action_callback = lambda s,c: PygameTerminal.present_instant_action(term,s,c)
        initial = sim.turn,sim.clock.minute
        self.assertTrue(sim.execute(PickupCommand(1,1,0)).instant_action)
        cue = term._instant_gesture.gesture
        self.assertEqual((cue.action,cue.facing),("gather",(1,0)))
        self.assertFalse(sim.execute(PickupCommand(1,1,0)).instant_action)
        self.assertEqual(initial,(sim.turn,sim.clock.minute))

    def test_real_introduction_join_and_farewell_pair_only_after_success(self):
        sim, _ = prepared_engine(self)
        npc = resident('npc:visitor')
        sim.state.npcs[npc.uid] = npc
        sim.npcs.rebuild_spatial_index()
        term = Box(pg=pg, _reduced_motion=False)
        sim._instant_action_callback = lambda s,c: PygameTerminal.present_instant_action(term,s,c)
        initial = sim.turn, sim.clock.minute
        look = player_look(sim.state)
        actors = {'player': (WorldFoot(9.5,9.5), look), 'npc:'+npc.uid: (WorldFoot(10.5,9.5), look)}
        self.assertFalse(sim.execute(CompanionCommand(1,npc.uid)).instant_action)
        for command, expected in ((IntroduceNPCCommand(1,npc.uid),'wave'),
                                  (CompanionCommand(1,npc.uid),'handshake'),
                                  (CompanionCommand(1,npc.uid,True),'wave')):
            self.assertTrue(sim.execute(command).instant_action)
            before = sim.state.to_dict()
            with patch('worldseed.presentation.screen_actors.monotonic', side_effect=[1.,1.45,2.5]):
                first = posed_actors(term,0,actors)
                later = posed_actors(term,0,actors)
                end = posed_actors(term,0,actors)
            self.assertEqual(first['player'].pose, Pose(1,0,expected,0))
            self.assertEqual(first['npc:'+npc.uid].pose, Pose(-1,0,expected,0))
            self.assertGreater(later['player'].pose.phase, 0)
            self.assertEqual(end['player'].pose, look.pose)
            self.assertIsNone(term._instant_gesture)
            self.assertEqual(before,sim.state.to_dict())
            self.assertFalse(sim.execute(command).instant_action)
        self.assertEqual(initial,(sim.turn,sim.clock.minute))

    def test_hidden_partner_reduced_motion_and_paused_combat(self):
        state = LivingWorldState()
        term = Box(_reduced_motion=False)
        motion = LocalMotion()
        look = player_look(state)
        view = Box(actors=(), viewer=WorldFoot(0,0), viewer_look=look)
        command = SpriteCommand('actor:gpu-viewer','idle',1,bytes(4),1,1,(0,0,8,8),((0,0,8,8),))
        mats = Mock()
        mats.character.return_value = 'react',1,bytes(4),1,1
        motion.capture(view,(command,),100,None,0,wall=12.,materials=mats)
        PygameTerminal.present_instant_action(term,Box(state=state),IntroduceNPCCommand(1,'hidden'))
        self.assertFalse(instant_poses(term,motion.gait,motion.viewer_id,'actor:npc:',12.))
        self.assertIsNone(term._instant_gesture)
        term._reduced_motion=True
        PygameTerminal.present_instant_action(term,Box(state=state),IntroduceNPCCommand(1,'visible'))
        self.assertIsNone(term._instant_gesture)
        motion.capture(view,(command,),90,dict(direction='taken'),0,wall=15.,materials=mats)
        motion.animate((command,),0,wall=15.1)
        self.assertEqual(mats.character.call_args.args[0].pose.action,'stagger')
        self.assertEqual(motion.animate((command,),0,wall=15.3),(command,))
        for source, expected in (('Town defender', False), ('Player', True)):
            motion.capture(view,(command,),90,dict(direction='dealt',source=source),0,wall=16.,materials=mats)
            self.assertEqual(motion.animate((command,),0,wall=16.1)!=(command,),expected)

    def test_gpu_handshake_uses_both_visible_positions_and_releases_on_movement(self):
        state = LivingWorldState()
        term = Box(_reduced_motion=False, _input_mode='ui')
        motion = LocalMotion()
        look = player_look(state)
        other = Box(uid='npc:guest',foot=WorldFoot(1,1),authorized_visible=True,look=look)
        view = Box(actors=(other,),current_cells={(1,1,0)},viewer=WorldFoot(0,0),viewer_look=look)
        actor = SpriteCommand('actor:gpu-viewer','idle',1,bytes(4),1,1,(0,0,8,8),((0,0,8,8),))
        commands = actor, replace(actor,visual_id='actor:npc:guest')
        mats = Mock()
        mats.character.return_value = 'greeting',1,bytes(4),1,1
        motion.capture(view,commands,100,None,0,materials=mats)
        PygameTerminal.present_instant_action(term,Box(state=state),CompanionCommand(1,'guest'))
        def frame(wall):
            poses = instant_poses(term,motion.gait,motion.viewer_id,'actor:npc:',wall)
            return motion.animate(commands,0,instant=poses)
        self.assertEqual(frame(1.),commands)
        term._input_mode='world'
        frame(5.)
        self.assertEqual([call.args[0].pose for call in mats.character.call_args_list],
                         [Pose(1,1,'handshake',0),Pose(-1,-1,'handshake',0)])
        frame(5.4)
        self.assertGreater(mats.character.call_args.args[0].pose.phase,0)
        view.viewer=WorldFoot(.1,.1)
        motion.capture(view,commands,100,None,.1,materials=mats)
        frame(5.5)
        self.assertIsNone(term._instant_gesture)

    def test_yielding_overrides_work_but_never_unconsciousness(self):
        state = LivingWorldState()
        sim = Box(state=state,clock=Box(minute=10))
        npc = resident('visitor')
        npc.hp=25
        npc.tasks=[dict(kind='move')]
        self.assertEqual(npc_posture(sim,npc,Pose(),'',10),Pose())
        state.tactical_foe=npc.uid
        self.assertEqual(npc_posture(sim,npc,Pose(),'',10).action,'beg')
        state.combat_recovery[npc.uid]=12
        down=Pose(action='downed')
        self.assertEqual(npc_posture(sim,npc,down,'',10),down)

    def test_only_winning_dice_player_cheers_during_the_recent_round(self):
        state = LivingWorldState()
        sim = Box(state=state,seed=b'dice')
        a,b = resident('a'),resident('b')
        a.family_uid=b.family_uid='home'
        state.households['home']=HouseholdState('home','',member_uids=['a','b'])
        with patch.object(tavern_rounds,'hash_u64',side_effect=[5,2]):
            tavern_rounds._pair(sim,30,a,b,2)
        before=state.to_dict()
        self.assertEqual(npc_posture(sim,a,Pose(),'playing dice (tipsy)',31).action,'cheer')
        self.assertEqual(npc_posture(sim,b,Pose(),'playing dice',31).action,'sit')
        self.assertEqual(npc_posture(sim,a,Pose(),'playing dice',33).action,'sit')
        self.assertNotEqual(npc_posture(sim,a,Pose(),'',31).action,'cheer')
        self.assertEqual(npc_posture(sim,a,Pose(),'drinking ale (tipsy)',31).action,'drink')
        self.assertEqual(npc_posture(sim,a,Pose(),'socializing',31).action,'talk')
        self.assertEqual(before,state.to_dict())

    def test_mourning_needs_fresh_visible_adjacent_body_and_personal_bond(self):
        state = LivingWorldState()
        a,b,c = resident('a'),resident('b'),resident('c')
        state.npcs.update(a=a,b=b,c=c)
        b.alive=False
        a.spouse_uid=b.uid
        state.graves['grave:b']=GraveState('grave:b','b','Iris',10,9,0,10,'body')
        before=state.to_dict()
        look=player_look(state)
        scene=(('npc:a',WorldFoot(9,9),look), ('npc:c',WorldFoot(10,10),look),
               ('body:b',WorldFoot(10,9),replace(look,pose=Pose(action='dead'))))
        motion=LocalMotion()
        for minute, seen,expected in ((10,False,'idle'), (10,True,'mourn'), (20,True,'idle')):
            rows=tuple(Box(uid=k,foot=p,look=v,authorized_visible=True) for k,p,v in scene)
            cells={r.foot.cell for r in rows}
            if not seen:
                cells.remove((10,9,0))
            view=Box(actors=rows,current_cells=cells,viewer=WorldFoot(8,8),minute=minute)
            motion.capture(view,(),100,None,0,state=state)
            self.assertEqual(motion.looks['actor:npc:a'].pose.action,expected)
            self.assertEqual(motion.looks['actor:npc:c'].pose.action,'idle')
        self.assertEqual(before,state.to_dict())
