"""Interactions between nearby people, earned knowledge, levels and the two renderers."""
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed.sim.commands import WaitCommand
from worldseed.systems import language, listening, progression, talents, town_talk
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect
from worldseed.systems.state import LivingWorldState, SettlementState
from worldseed.ui import lore_entries, speech_bubbles


class ListeningTests(TestCase):
    def setUp(self):
        self.sim, self.a, self.b, _ = training_ground(self)
        self.state = self.sim.state
        self.set_time(640)

    def set_time(self, minute):
        self.sim.clock.minute = self.state.clock_minute = minute

    def council(self):
        self.a.settlement_id = self.b.settlement_id = "town"
        self.b.occupation = "mayor"
        town = SettlementState("town","Hill",0,0,10,10,12,"","","")
        self.state.settlements["town"] = town
        from worldseed.systems.outlaws import activate
        camp = Box(uid="structure:camp",function="captain_pavilion",entrance=(20,10),destroyed=False)
        activate(self.sim,town,Box(plan=Box(version=16),structures=(camp,),roads=()))
        return town

    def grant(self, tag, count=1):
        tree = self.state.player_talent_tree
        slot = talents.slots("listening")[tag]
        tree["listening"] = tree.get("listening",0) | sum(1<<(slot+i*20) for i in range(count))

    def test_live_lines_use_whole_sentences_and_tone_specific_distance(self):
        text = "Less talk and more work before the sun goes down!"
        self.assertTrue(listening.speak(self.sim,self.a,text,tone="whisper",emoji="?"))
        line = self.sim.heard_speech[-1]
        self.assertEqual((line.text,line.tone,line.emoji),(text,"whisper","?"))
        self.a.y = 16
        with patch.object(self.sim.stealth,"visible_from",return_value=True):
            self.assertFalse(listening.speak(self.sim,self.a,text,tone="whisper"))
            self.assertTrue(listening.speak(self.sim,self.a,text,tone="shout",emoji="anger"))
            self.assertEqual(self.sim.heard_speech[-1].text,text)
            self.a.y = 24
            self.assertTrue(listening.speak(self.sim,self.a,text,tone="shout"))
            self.assertNotEqual(self.sim.heard_speech[-1].text,text)
            self.assertEqual(len(self.sim.heard_speech),1)

    def test_real_clock_boundary_earns_skill_and_level_without_replay(self):
        self.state.player_experience = 99
        self.set_time(639)
        self.sim.advance_realtime(1)
        self.assertEqual(len(self.sim.heard_speech),2)
        self.assertGreater(self.state.player_skill_xp["listening"],0)
        self.sim.advance_realtime(1)
        self.assertEqual(self.state.player_skill_checks["listening"],1)
        notice = [e.message for e in self.sim.log if "Level up!" in e.message]
        self.assertEqual(notice,["Level up! Level 2 · +2 talent points · +1 attribute point"])

    def test_wait_hears_at_most_one_exchange(self):
        self.sim.execute(WaitCommand(1,18))
        self.assertEqual(self.state.player_skill_checks.get("listening",0),1)

    def test_civic_intel_is_relevant_and_retained_without_identity_leak(self):
        self.council()
        self.state.introduced_npcs.clear()
        listening.sample(self.sim)
        reply = self.sim.heard_speech[1]
        self.assertIn("east", reply.text)
        self.assertTrue(all("Nearby voice" in e.message for e in self.sim.log[-2:]))
        self.assertIn(reply.text,self.state.player_rumors)
        self.assertTrue(any(reply.text in entry.text for entry in lore_entries.reading_list(self.sim)["Journey"]))
        self.assertFalse(self.state.introduced_npcs)
        self.assertEqual(LivingWorldState.from_dict(self.state.to_dict()).player_rumors,[reply.text])
        self.set_time(648)
        self.state.frontier["town"].update(cleared=True,captives={"prisoner":{"site":"stockade"}})
        listening.sample(self.sim)
        self.assertIn("stockade holds 1 prisoner",self.sim.heard_speech[1].text)

    def test_market_and_outlaw_conversations_read_actual_records(self):
        town = self.council()
        self.b.occupation = "farmer"
        town.stocks["core:wood"] = 3
        town.prices["core:wood"] = 8
        news = [town_talk.exchange(self.sim,self.a,self.b,i) for i in range(1,120)]
        self.assertTrue(any("8 copper" in n.reply for n in news))
        self.assertTrue(any(n.topic=="jobs" for n in news))
        for i,npc in enumerate((self.a,self.b)):
            npc.uid = "bandit:"+str(i)
            npc.backstory = {"district":"town"}
            npc.settlement_id = ""
        self.assertTrue(town_talk.exchange(self.sim,self.a,self.b,1).reply.startswith("Our camp"))

    def test_distance_fragments_range_and_real_talent_benefit(self):
        for npc in (self.a,self.b):
            npc.x = 18
        self.sim.npcs.rebuild_spatial_index()
        listening.sample(self.sim)
        self.assertTrue(any("…" in row.text for row in self.sim.heard_speech))
        self.assertFalse(self.state.player_rumors)
        self.set_time(648)
        for npc in (self.a,self.b):
            npc.x = 21
        self.sim.npcs.rebuild_spatial_index()
        listening.sample(self.sim)
        self.assertEqual(self.state.player_skill_checks["listening"],1)
        self.grant("reach",6)
        listening.sample(self.sim)
        self.assertEqual(self.state.player_skill_checks["listening"],2)
        rank = lambda tag: 12 if tag=="numbers" else 0
        self.assertNotIn("92",listening.fragments("Trade 92 copper now",40,20,lambda _:0)[0])
        self.assertIn("92",listening.fragments("Trade 92 copper now",40,20,rank)[0])

    def test_unfamiliar_language_does_not_leak_journal_or_report(self):
        self.council()
        self.a.culture_id = self.b.culture_id = language.CODES[0]
        self.grant("accent")
        with patch.object(language,"check",return_value=(False,"missed")) as attempt:
            listening.sample(self.sim)
            attempt.assert_called_once()
        self.assertNotIn("east",self.sim.heard_speech[1].text)
        self.assertFalse(self.state.player_rumors)

    def test_same_floor_walls_and_sleep(self):
        plan = InteriorPlan("hall","b","d",9,9,0,8000,8000)
        self.state.interiors[plan.uid] = plan
        put = self.sim.interiors._put_actor
        put("player",InteriorActor(plan.uid,1000,2000))
        put(self.a.uid,InteriorActor(plan.uid,2000,2000))
        listening.sample(self.sim)
        self.assertFalse(self.state.player_skill_checks)
        put(self.b.uid,InteriorActor(plan.uid,2400,2600,action="resting"))
        listening.sample(self.sim)
        self.assertFalse(self.state.player_skill_checks)
        self.state.interior_actors[self.b.uid].action = "idle"
        plan.walls.append(InteriorRect(1600,0,100,8000))
        listening.sample(self.sim)
        self.assertFalse(self.state.player_skill_checks)
        plan.walls.clear()
        listening.sample(self.sim)
        self.assertEqual(self.state.player_skill_checks["listening"],1)
        self.assertFalse(speech_bubbles.active(self.sim))
        self.assertEqual(len(speech_bubbles.active(self.sim,"hall")),1)

    def test_bubbles_follow_admitted_pixels_without_mutating_the_world(self):
        import pygame as pg
        from worldseed.ui.pygame_terminal import PygameTerminal
        listening.sample(self.sim)
        before = self.state.to_dict()
        pg.font.init()
        term = PygameTerminal()
        term.pg, term.screen = pg,pg.Surface((650,400),pg.SRCALPHA)
        term.small_font = pg.font.Font(None,17)
        term._theme = dict(panel2=(5,20,20),edge=(80,90,90),text=(250,235,202))
        viewport = pg.Rect(30,20,540,310)
        first,second = self.sim.heard_speech
        cmd = Box(visual_id="actor:npc:"+first.uid, bounds=(178,206,201,239),remembered=True,opacity=1.)
        term._world_commands = [cmd]
        snapshot = Box(interior_scene=None)
        speech_bubbles.gpu(term,self.sim,viewport,snapshot)
        self.assertFalse(term.screen.get_bounding_rect())
        cmd.remembered = False
        speech_bubbles.gpu(term,self.sim,viewport,snapshot)
        rect = term.screen.get_bounding_rect()
        self.assertTrue(viewport.contains(rect))
        self.assertEqual(rect.bottom,205)
        self.assertEqual(self.state.to_dict(),before)
        self.set_time(643)
        self.assertEqual(speech_bubbles.active(self.sim),(second,))
        # A visible turn remains with its reply. Moving into memory removes it.
        from unittest.mock import patch
        term._world_commands.append(Box(visual_id="actor:npc:"+second.uid,
            bounds=(201,206,224,239),remembered=False,opacity=1.))
        term._reduced_motion = False
        for now in (1200,1290,1420):
            with patch.object(pg.time,"get_ticks",return_value=now):
                speech_bubbles.gpu(term,self.sim,viewport,snapshot)
            if now!=1200:
                (uid,top),(other,bottom)=term._speech_boxes
                self.assertEqual((uid,other),(first.uid,second.uid))
                self.assertLess(top.bottom,bottom.top)
                self.assertTrue(viewport.contains(top) and viewport.contains(bottom))
        cmd.remembered=True
        term._reduced_motion=True
        speech_bubbles.gpu(term,self.sim,viewport,snapshot)
        self.assertEqual([k for k,r in term._speech_boxes],[second.uid])
        self.set_time(646)
        self.assertFalse(speech_bubbles.active(self.sim))

    def test_level_notice_grants_are_combined_and_preserve_result(self):
        self.state.player_experience = 1900
        self.sim._message("Done")
        progression.announce(self.sim,1619,preserve_result=True)
        self.assertEqual(self.sim.log[-1].message,"Done")
        self.assertEqual(self.sim.log[-2].message,"Level up! Level 11 · +5 talent points · +3 attribute points")
        self.assertEqual(progression.level_notice(1900,1901),"")
