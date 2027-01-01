"""Real steps, retained conversation navigation and persistent local companions."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch, Mock

from tests.test_auto_pickup import FakeSim
from tests.test_homestead_safety import prepared_engine
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.approach_walk import ApproachWalk, displayed_foot
from worldseed.sim.commands import CompanionCommand, MartialLessonCommand, MoveCommand
from worldseed.systems import fighting, martial_training, party
from worldseed.systems.state import LivingWorldState, NPCState, pos_key
from worldseed.ui.auto_pickup import execute_visible_pickup


def training_ground(case, path=None):
    sim, db = prepared_engine(case, path=path)
    sim._ensure_nearby_world = lambda *a, **kw: None
    master = NPCState("npc:master", "Enya", 38, "guard", [], 10, 9, 0, "", "",
                      skills={"melee": 3}, equipment={"hand":"core:iron_sword"},
                      inventory={"core:iron_sword":1})
    student = NPCState("npc:runner", "Lou", 23, "hunter", [], 9, 10, 0, "", "")
    for actor in (master, student):
        sim.state.npcs[actor.uid] = actor
        sim.state.discovered_npcs.append(actor.uid)
        sim.state.introduced_npcs.append(actor.uid)
        sim.visible_tiles_set.add(pos_key(actor.x, actor.y, actor.z))
    sim.npcs.rebuild_spatial_index()
    return sim, master, student, db


class PartyTests(TestCase):
    def test_travel_orders_and_recovery(self):
        sim, master, ally, _ = training_ground(self)
        sim.execute(CompanionCommand(1, ally.uid))
        self.assertEqual(party.members(sim), [ally])
        for step in range(3):
            previous = WorldPos(ally.x, ally.y, ally.z)
            sim.execute(MoveCommand(1, 0, -1))
            self.assertLessEqual(party._distance(ally,previous),1)
            self.assertIn(ally,sim.npcs.nearby_npcs(WorldPos(ally.x,ally.y,ally.z),0))
        self.assertLess(ally.y, 10)
        target = NS(uid="wolf", x=ally.x + 1, y=ally.y, z=0, hp=10)
        strike = Mock(return_value="Trained strike")
        party.command(sim,"focus",target)
        self.assertEqual(party.combat_step(sim,target,strike), ["Trained strike"])
        strike.assert_called_once_with(ally,target)
        party.command(sim,"parley")
        self.assertFalse(party.combat_step(sim,target,strike))
        sim.state.combat_recovery[ally.uid] = sim.clock.minute + 20
        party.command(sim,"retreat",target)
        self.assertFalse(party.combat_step(sim,target,strike))
        sim.state.combat_recovery.clear()
        self.assertTrue(party.combat_step(sim,target,strike))
        self.assertEqual(party._distance(target,ally),2)
        strike.assert_called_once()

    def test_booking_off_duty_guard_and_dismissal(self):
        sim, master, student, _ = training_ground(self)
        master.tasks = [{"kind":"perform", "action":"work", "started_minute":0}]
        sim.execute(CompanionCommand(1, master.uid))
        self.assertFalse(party.members(sim))
        master.tasks.clear()
        sim.execute(CompanionCommand(1, master.uid))
        self.assertEqual(party.members(sim),[master])
        sim.execute(CompanionCommand(1, master.uid, True))
        self.assertFalse(party.members(sim))
        sim.state.combat_recovery[student.uid] = sim.clock.minute + 20
        self.assertFalse(party.advance(sim,student,WorldPos(11,11,0)))

    def test_training_shared_moves_time_and_save(self):
        sim, master, ally, db = training_ground(self)
        sword = fighting.npc_weapon(sim, master)
        self.assertEqual(martial_training.family(sword), "sword")
        sim.execute(CompanionCommand(1, ally.uid))
        before = sim.state.to_dict()
        offers = martial_training.offers(sim, master)
        self.assertIn((ally.uid, "sword"),offers)
        self.assertEqual(before,sim.state.to_dict())
        name = party.specialty_name(sim, master, sword)
        self.assertIn(master.name,name)
        self.assertNotEqual(party.specialty_name(sim,master,None),name)
        self.assertFalse(party.specialty_name(sim,"player",sword))
        for actor in ("player",ally):
            uid = "player" if actor == "player" else actor.uid
            cmd = MartialLessonCommand(1, master.uid, uid, "sword")
            minute = sim.clock.minute
            sim.execute(cmd)
            self.assertEqual(sim.clock.minute,minute+martial_training.LESSON_MINUTES)
            self.assertEqual(party.specialty_name(sim,actor,sword),name)
            self.assertIn(name,[m.name for m in fighting.moves(sim,sword,actor)])
            self.assertFalse(party.specialty_name(sim,actor,None))
            sim.execute(cmd)
            self.assertEqual(sim.clock.minute,minute+martial_training.LESSON_MINUTES)
        raw = sim.state.to_dict()
        self.assertFalse(validate_sim_state(raw))
        loaded = LivingWorldState.from_dict(raw)
        self.assertEqual(loaded.player_party, [ally.uid])
        self.assertEqual(loaded.combat_forms,loaded.npcs[ally.uid].combat_forms)
        self.assertEqual(loaded.combat_forms["sword"]["name"], name)
        db.save_state(turn=0,tile_deltas={},player_id=1,position=sim.player_pos,inventory={},sim_state=raw)
        self.assertFalse(db.verify())
        raw["player_party"] = ["orphan"]
        raw["combat_forms"]["sword"]["rank"] = 100
        self.assertIn("invalid player party",validate_sim_state(raw))
        self.assertIn("invalid player combat forms",validate_sim_state(raw))
        self.assertEqual(LivingWorldState.from_dict({}).player_party, [])

    def test_tactical_orders_use_trained_companion_against_chosen_target(self):
        from worldseed.sim.commands import TacticalCommand
        sim, master, ally, _ = training_ground(self)
        sim.execute(CompanionCommand(1, ally.uid))
        sim.execute(MartialLessonCommand(1, master.uid, ally.uid, "fist"))
        name = party.specialty_name(sim,ally,None)
        self.assertTrue(name)
        enemy = NPCState("npc:rival","Rival",32,"hunter",[],10,10,0,"","")
        sim.state.npcs[enemy.uid] = enemy
        sim.npcs.rebuild_spatial_index()
        sim.visible_tiles_set.add(pos_key(enemy.x,enemy.y,enemy.z))
        sim.execute(TacticalCommand(1,enemy.uid,"focus"))
        self.assertEqual(sim.state.party_target,enemy.uid)
        self.assertTrue(any(name in entry.message for entry in sim.log))
        here = (ally.x,ally.y)
        sim.execute(TacticalCommand(1,enemy.uid,"retreat"))
        self.assertEqual(sim.state.party_order,"retreat")
        self.assertNotEqual(here,(ally.x,ally.y))
        sim.execute(TacticalCommand(1,enemy.uid,"follow"))
        self.assertEqual(sim.state.party_order,"follow")
        self.assertFalse(sim.state.party_target)

    def test_instructor_variation_and_privacy(self):
        sim, master, learner, _ = training_ground(self)
        sword = fighting.npc_weapon(sim,master)
        original = party.specialty_name(sim,master,sword)
        master.skills["melee"] = 2
        self.assertNotEqual(original, party.specialty_name(sim,master,sword))
        sim.state.introduced_npcs.remove(master.uid)
        self.assertNotIn(master.name, party.specialty_name(sim,master,sword))
        self.assertFalse(martial_training.offers(sim,master))
        sim.state.introduced_npcs.append(master.uid)
        sim.visible_tiles_set.discard(pos_key(learner.x,learner.y,learner.z))
        cmd = MartialLessonCommand(1,master.uid,learner.uid,"fist")
        minute = sim.clock.minute
        sim.execute(cmd)
        self.assertFalse(learner.combat_forms)
        self.assertEqual(sim.clock.minute,minute)

    def test_lost_contact_never_teleports_a_follower(self):
        sim, _, learner, _ = training_ground(self)
        sim.execute(CompanionCommand(1,learner.uid))
        learner.x = 80
        sim.npcs._index_npc(learner)
        party.follow(sim)
        self.assertEqual(learner.x,80)
        self.assertFalse(sim.state.player_party)

    def test_company_menu_esc_restores_conversation(self):
        from tests.test_dev61_conversation_integration import (Dev61ConversationIntegrationTests,
                                                               GraphicalClockedTerminal)
        from worldseed.app import _conversation_menu
        fixture = Dev61ConversationIntegrationTests()
        fixture.setUpClass()
        sim, npc, ctx, clock, driver, advances = fixture.fixture()
        from worldseed.systems.ai import NPCSystem
        sim.npcs = NPCSystem(sim.state,sim.seed,None)
        npc.occupation = "guard"
        before = sim.state.to_dict()
        term = GraphicalClockedTerminal(self, sim, clock, driver, [
            lambda frame: f"UI_SELECT:{frame['rows'].index('company')}", "ESC", "ESC"])
        with patch("worldseed.sim.realtime.time.monotonic", side_effect=lambda: clock.now):
            _conversation_menu(ctx,term,npc)
        self.assertEqual(before,sim.state.to_dict())
        self.assertTrue(any('join' in f.get('rows',[]) for f in term.frames))
        self.assertEqual(term.frames[-1]["selected"],term.frames[-1]["rows"].index("company"))


class ApproachTests(TestCase):
    def test_pending_field_cancel_and_lost_focus_both_stop_approach(self):
        term = Mock(_field_cancel=True, _focused=True)
        term.pg.event.get.return_value = []
        walk = ApproachWalk(term, FakeSim(), Mock())
        self.assertTrue(walk.interrupted())
        term._field_cancel, term._focused = False, False
        self.assertTrue(walk.interrupted())
        term._focused = True
        self.assertFalse(walk.interrupted())

    def test_step_transition_interrupts_before_pickup(self):
        for cancel in (True, False):
            sim = FakeSim()
            sim.state.player_fx = sim.state.player_fy = .5
            sim.state.ground_piles[pos_key(4,0,0)] = NS(items={"core:stone":1})
            def animate(start, end):
                self.assertEqual(start,(.5,.5))
                self.assertEqual(end,(1.5,.5))
                self.assertEqual(sim.player_pos,WorldPos(1,0,0))
                sim.fight = not cancel
                return not cancel
            animate.interrupted = lambda:False
            text = execute_visible_pickup(sim,1,WorldPos(4,0,0),animate=animate)
            self.assertIn("cancelled" if cancel else "Combat",text)
            self.assertEqual(sim.calls,[MoveCommand(1,1,0)])

    def test_frames_use_visual_foot_only(self):
        sim = FakeSim()
        frames = []
        term = Mock()
        term.pg.event.get.return_value = []
        animate = ApproachWalk(term,sim,lambda:frames.append(displayed_foot(sim).x))
        with patch("worldseed.presentation.approach_walk.time.perf_counter",side_effect=[0,0,.085,.18]):
            self.assertTrue(animate((.5,.5),(1.5,.5)))
        self.assertEqual(frames,[.5,1.,1.5])
        self.assertIsNone(displayed_foot(sim))
        self.assertEqual(sim.player_pos,WorldPos(0,0,0))
