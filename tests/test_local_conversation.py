"""Local testimony and player choices use the real conversation command."""
from copy import deepcopy
from unittest import TestCase

from tests import test_dev90_chat
from tests.test_dialogue_tree_navigation import RecordingDialogueTerm
from worldseed import app
from worldseed.systems import kin_talk, language
from worldseed.systems.state import LivingWorldState
from worldseed.ui import chat, chat_threads
from worldseed.ui.session import RouteState


class LocalConversation(TestCase):
    def setUp(self):
        game = test_dev90_chat.ChatTests()
        self.addCleanup(game.doCleanups)
        game.setUp()
        self.sim, self.npc, self.ctx = game.sim, game.target, game.ctx
        self.ask = game.ask
        self.npc.relationships["player"] = {}
        self.npc.traits = []
        self.npc.occupation = "guard"
        self.npc.age = 30
        self.npc.thirst = self.npc.hunger = self.npc.rest = self.npc.pain = 0
        self.npc.hp = 100

    def test_public_claims_need_no_luck_but_fear_still_matters(self):
        sim, npc = self.sim, self.npc
        town = sim.state.settlements[npc.settlement_id]
        town.stocks["core:wood"] = 12
        npc.traits = ["suspicious"]
        self.assertIn("local boundary", app._learn_area_from_npc(self.ctx, npc))
        self.assertIn("Wood", sim.state.learned_regions["0,0"]["resources"])
        self.assertIn("one ripe plant", self.ask("field_rules"))
        sim.state.learned_regions.clear()
        npc.relationships["player"]["fear"] = 50
        self.assertIn("not ready", app._learn_area_from_npc(self.ctx, npc))
        self.assertFalse(sim.state.learned_regions)

    def test_basic_shared_language_unlocks_landmarks_not_distant_or_private_facts(self):
        code = language.CODES[0]
        self.npc.language_fluency = {code:100, language.TRADE:0}
        self.sim.state.player_languages[code] = 40
        self.assertIn("local",dict(chat.choices(self.sim, self.npc, RouteState("chat",""))))
        options = dict(chat.choices(self.sim, self.npc, RouteState("local","")))
        self.assertIn("place", options)
        self.assertNotIn("roads", options)
        self.assertIn("Oakmead", self.ask("place"))
        self.assertIn("75%", self.ask("roads"))
        self.assertIn("75%", self.ask("family"))

    def test_care_unlocks_personal_testimony_without_farming_points(self):
        npc = self.npc
        npc.hunger = 80
        self.assertFalse(kin_talk.willing(self.sim.state, npc))
        result = self.ask("rapport:listen")
        self.assertIn("bread", result)
        self.assertIn("Trust +3", result)
        self.assertTrue(kin_talk.willing(self.sim.state, npc))
        before = deepcopy(npc.relationships)
        self.ask("rapport:respect")
        self.ask("well")
        self.assertEqual(npc.relationships, before)
        saved = LivingWorldState.from_dict(self.sim.state.to_dict())
        self.sim.state.npcs[npc.uid] = saved.npcs[npc.uid]
        self.assertIn("No further change", self.ask("rapport:listen"))
        self.assertEqual(saved.npcs[npc.uid].relationships, before)

    def test_bad_timing_hurts_and_repetition_cannot_stack(self):
        self.npc.rest = 80
        self.assertIn("Trust -1", self.ask("rapport:jest"))
        rel = self.npc.relationships["player"]
        self.assertLess(rel["affection"], 0)
        self.ask("rapport:jest")
        self.assertEqual(rel["trust"], -1)
        self.assertIn("Trust +3",self.ask("rapport:apology"))
        self.assertNotIn("rapport:apology", dict(chat.choices(self.sim,self.npc,RouteState("rapport",""))))
        self.assertIn("No further change",self.ask("rapport:space"))

    def test_same_compliment_depends_on_trust_and_disposition(self):
        self.npc.traits.append("suspicious")
        self.assertIn("Trust -1", self.ask("rapport:respect"))
        self.npc.relationships["player"]["trust"] = 10
        self.sim.clock.minute += 180
        self.assertIn("Trust +2", self.ask("rapport:respect"))
        self.assertEqual(self.npc.relationships["player"]["trust"], 12)

    def test_farmer_trade_route_uses_the_live_grant_and_rechecks_distance(self):
        from unittest.mock import patch
        self.npc.occupation = "farmer"
        with patch("worldseed.systems.harvest_rights.offer", return_value="Harvest wheat"), \
             patch("worldseed.systems.harvest_rights.accept", return_value="One row") as grant:
            rows = dict(chat.choices(self.sim,self.npc,RouteState("trade","")))
            self.assertEqual(rows["harvest_job"], "Harvest wheat")
            grant.assert_not_called()
            self.assertEqual(self.ask("harvest_job"), "One row")
            self.npc.x += 200
            self.assertNotEqual(self.ask("harvest_job"), "One row")
            grant.assert_called_once_with(self.sim,self.npc)

    def test_submenu_backtracks_and_observes_without_changing_standing(self):
        def pick(key):
            return lambda frame: "UI_SELECT:"+str(frame["rows"].index(key))
        term = RecordingDialogueTerm([pick("personal"),pick("rapport"),"ESC","ESC","ESC"],capacity=20)
        before = deepcopy(self.sim.state.to_dict())
        chat.speak(self.ctx,term,self.npc)
        frame = term.frames[2]
        for key in ("rapport:listen","rapport:jest","rapport:pry","flatter","bluff"):
            self.assertIn(key,frame["rows"])
        parent = term.frames[3]
        self.assertEqual(parent["rows"][parent["selected"]],"rapport")
        self.assertEqual(before,self.sim.state.to_dict())
        self.assertFalse(chat_threads.practical_links(self.sim,self.npc,"bond"))
        self.assertIn("ask:shift", dict(chat_threads.practical_links(self.sim,self.npc,"work")))
