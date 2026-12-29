"""Physical interaction, live hit silhouettes and shared sneak detection."""
from contextlib import nullcontext
from copy import deepcopy
from types import SimpleNamespace as NS
from unittest import TestCase, skipUnless
from unittest.mock import patch

from tests import test_dev90_chat as chat, test_gpu_interiors as gpu
from tests import test_interior_presentation as presentation, test_interior_security as security
from tests.test_ui_rc2 import _fake_term
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.sim.commands import MoveCommand
from worldseed.systems import conversation, stealth_response
from worldseed.systems.interior_state import InteriorActor, InteriorRect
from worldseed.systems.state import LivingWorldState, NPCState
from worldseed.ui import encounter_panel, interior_view, room_targets
from worldseed.ui.pygame_terminal import PygameTerminal


class ResidentTests(TestCase):
    setUp = chat.ChatTests.setUp
    inside = chat.ChatTests.inside

    def test_confront_talk_opens_actual_chat_for_each_stranger_once(self):
        sim = self.sim
        sim.state.introduced_npcs.clear()
        before = sim.state.player_experience
        minute = sim.clock.minute
        for person in (self.guard,self.target):
            term = _fake_term(['UI_SELECT:0','ESC'])
            term._live_panels = NS(clock=NS(pause_realtime=nullcontext),refresh=lambda:None)
            with patch.object(encounter_panel,'_show',return_value=('UI_ACTION:parley',None,None)):
                app._encounter_action(self.ctx,term,person.uid)
            self.assertFalse(term.keys)
            self.assertIn(person.uid,sim.state.introduced_npcs)
            self.assertFalse(sim.state.tactical_foe)
            self.assertFalse(sim.npcs.speaker_uid)
            sim.introduce_npc(person.uid)
        self.assertEqual(sim.clock.minute,minute)
        self.assertEqual(sim.state.player_experience,before+20)
        self.assertEqual([event.xp for event in sim.log if event.xp],[10,10])

    def test_actor_click_keeps_selected_id_when_people_overlap_and_rechecks_sight(self):
        plan = self.inside()
        sim = self.sim
        sim.interiors._put_actor(self.guard.uid,InteriorActor(plan.uid,2200,1000))
        def choose(term,title,rows,**kw):
            self.assertIn('talk:'+self.target.uid,dict(rows))
            self.assertNotIn('talk:'+self.guard.uid,dict(rows))
            return 'talk:'+self.target.uid
        term = _fake_term([])
        with patch.object(app,'_select',side_effect=choose), patch.object(app,'_talk_action') as talk:
            app._interior_context_menu(self.ctx,term,1200,1000,'npc',self.target.uid)
            talk.assert_called_once_with(self.ctx,term,self.target.uid)
            plan.walls.append(InteriorRect(1700,0,10,5000))
            result = app._interior_context_menu(self.ctx,term,1200,1000,'npc',self.target.uid)
            self.assertIn('out of view',result)
            self.assertEqual(talk.call_count,1)

    def test_indoor_step_faces_watcher_and_memory_survives_reload(self):
        plan = self.inside()
        sim = self.sim
        sim.hunting.set_player_stance('stalk')
        actor = sim.state.interior_actors[self.target.uid]
        actor.x = 1800
        # The player starts beside the observer, then steps toward their front.
        self.target.facing_dx, self.target.facing_dy = 0, -1
        before = sim.state.player_experience
        sim.execute(MoveCommand(sim.player_id,0,-1))
        self.assertEqual(sim.state.player_experience,before+1)
        self.assertEqual(sim.state.player_skill_checks['stealth'],1)
        self.assertEqual(self.target.facing_dx,-1)
        self.assertIn('creeping',conversation._greeting(sim,self.target))
        self.assertFalse(self.guard.memories)
        restored = LivingWorldState.from_dict(sim.state.to_dict())
        self.assertTrue(stealth_response.recently_spotted(restored.npcs[self.target.uid],sim.clock.minute))
        self.assertFalse(sim.state.player_crime_heat)
        self.assertFalse(sim.state.security_incidents)

    def test_outdoor_reactions_are_discovery_safe_and_rate_limited(self):
        sim = self.sim
        sim.state.introduced_npcs.clear()
        sim.hunting.set_player_stance('stalk')
        self.target.facing_dx, self.target.facing_dy = 0, 1
        self.assertNotIn(self.target.uid,sim.stealth_snapshot()['seen_by'])
        stealth_response.notice(sim)
        self.assertFalse(self.target.memories)
        # An adjacent observer can still detect movement to the side and turn.
        self.target.facing_dx, self.target.facing_dy = 1, 0
        before = deepcopy(sim.state.to_dict())
        self.assertIn(self.target.uid,sim.stealth_snapshot()['seen_by'])
        self.assertEqual(sim.state.to_dict(),before)
        size = len(sim.log)
        before = sim.state.player_experience
        for _ in range(5):
            stealth_response.notice(sim)
        self.assertEqual(sim.state.player_experience,before)
        self.assertEqual(len(sim.log),size+1)
        self.assertNotIn(self.guard.name,sim.log[-1].message)
        self.assertNotIn(self.target.name,sim.log[-1].message)
        self.assertEqual((self.target.facing_dx,self.target.facing_dy),(0,-1))
        self.assertEqual(len(self.target.memories),1)
        self.assertFalse(sim.state.player_crime_heat)


class WatchTests(TestCase):
    fixture = security.InteriorSecurityTests.fixture

    def test_fractional_diagonal_reach_matches_between_the_street_and_room(self):
        state,plan,npc,sight,_,_=self.fixture()
        actor=state.interior_actors[npc.uid]
        # A 1.5 metre view reaches a diagonal neighbour on either side of a door.
        with patch('worldseed.systems.stealth.recognition_scale',return_value=32768), \
                patch.object(sight,'visible_from',return_value=True):
            for dx,dy,expected in ((1,1,True),(2,0,False),(-1,1,False)):
                street=sight._recognizes(npc,WorldPos(npc.x+dx,npc.y+dy),3,0,0,{})[0]
                room=sight._recognizes(npc,(actor.x+dx*1000,actor.y+dy*1000),3,0,0,{},
                                       plan=plan,actor=actor)[0]
                self.assertEqual((street,room),(expected,expected))

    def test_cone_preview_matches_witnesses_and_cannot_see_through_walls_or_in_sleep(self):
        state,plan,npc,sight,_,_ = self.fixture()
        state.player_stealth_mode = True
        state.player_hunting_stance = 'stalk'
        point = WorldPos(10,10)
        for reason in ('visible','wall','unconscious','resting'):
            with self.subTest(reason=reason):
                plan.walls = [InteriorRect(3450,0,40,12000)] if reason=='wall' else []
                state.combat_recovery = {npc.uid:650} if reason=='unconscious' else {}
                state.interior_actors[npc.uid].action = 'resting' if reason=='resting' else 'idle'
                before = deepcopy(state.to_dict())
                snap = sight.snapshot(point,600)
                expected = (npc.uid,) if reason=='visible' else ()
                self.assertEqual(snap['seen_by'],expected)
                self.assertEqual(sight.witnesses(point,600),expected)
                self.assertEqual(dict(snap['indoor_cells']).get((4,4),()),expected)
                self.assertEqual(state.to_dict(),before)

    def test_unregistered_resident_can_challenge_intruder_in_their_own_home(self):
        state,plan,npc,sight,system,door = self.fixture()
        npc.occupation='farmer'
        door.owner_uid=''
        system.note_interior_entry(plan,600,sight)
        self.assertTrue(system.update_response(WorldPos(10,10),601,sight))
        self.assertTrue(state.trespass_states[npc.home_id].warned)


@skipUnless(PygameTerminal.available(),'pygame optional')
class SpriteTests(TestCase):
    setUp = presentation.InteriorPresentationTests.setUp
    tearDown = presentation.InteriorPresentationTests.tearDown
    render = presentation.InteriorPresentationTests.render

    def test_software_right_click_above_feet_emits_actor_token(self):
        npc = NPCState('npc:one','Ada',29,'farmer',[],0,0,0,'','')
        actor = InteriorActor(self.plan.uid,6900,4850)
        self.sim.state.npcs[npc.uid] = npc
        self.sim.interiors.actors_in_space = lambda uid: (('player',self.player),(npc.uid,actor))
        self.render()
        context = self.term._interior_context
        region = next(r for r in context['object_regions'] if r['uid']==npc.uid)
        rect = region['rect']
        point = next((rect.x+x,rect.y+y) for y in range(rect.height//2)
                     for x in range(rect.width) if region['mask'].get_at((x,y)))
        self.assertGreater(actor.y-interior_view.pointer_units(self.term,point)[1],500)
        self.pg.event.post(self.pg.event.Event(self.pg.MOUSEBUTTONDOWN,button=3,pos=point))
        self.assertEqual(self.term.read_key(),'INTERIOR_OBJECT:npc:npc:one')

    def test_gpu_accepts_only_the_painted_admitted_actor(self):
        from worldseed.ui.gpu_terminal import GpuTerminal
        fixture = gpu.GPUInteriorContracts()
        sim,plan,player,actors = fixture.fixture()
        snapshot = gpu.capture_live_scene(sim,fixture.camera(sim))
        scene = snapshot.interior_scene
        frame = snapshot.gpu_frame(materials=gpu.Materials(),registry=self.reg,resource_style=lambda _: {})
        viewport = self.pg.Rect(0,0,640,480)
        camera = interior_view.InteriorCamera(-5500,-3000,.04,0,0)
        regions = room_targets.regions(self.pg,scene,frame.commands,viewport,camera)
        self.assertNotIn('private-person',{r['uid'] for r in regions})
        actor = next(r for r in regions if r['uid']=='visible')
        point = actor['rect'].center
        terminal = object.__new__(GpuTerminal)
        terminal._snapshot = snapshot
        terminal._last_mouse = point
        terminal._interior_context = dict(scene=scene,used=viewport,camera=camera,object_regions=regions)
        self.assertIs(room_targets.hit(terminal._interior_context,point),actor)
        with patch.object(PygameTerminal,'read_key',side_effect=[
                'INTERIOR_OBJECT:npc:private-person','INTERIOR_OBJECT:npc:visible','ESC']):
            self.assertEqual(terminal.read_key(),'INTERIOR_OBJECT:npc:visible')
        layer = self.pg.Surface(viewport.size,self.pg.SRCALPHA)
        sneak = {'indoor_cells':(((2,3),('visible',)),((1,3),('private-person',))), 'seen_by':('visible',)}
        interior_view.draw_indoor_watch(self.pg,layer,camera,viewport,sneak,{'visible'},
                                        (row.bounds for row in scene.tiles))
        self.assertGreater(layer.get_at(camera.to_screen(2200,3100)).a,0)
        self.assertEqual(layer.get_at(camera.to_screen(1200,3100)).a,0)
