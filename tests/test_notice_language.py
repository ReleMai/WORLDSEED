"""The title, words, numerals, action costs and claim requirements share one page."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CommissionCommand, ConverseCommand, ExamineSignCommand
from worldseed.systems import board_text, language, commissions
from worldseed.systems.commission_state import Commission
from worldseed.systems.state import CultureState, LivingWorldState, SettlementState, pos_key
from worldseed.ui import quest_board
from worldseed.ui.session import NavigationStack, RouteState


class NoticeLanguage(unittest.TestCase):
    def setUp(self):
        sim, _, npc, _ = training_ground(self)
        self.sim, self.npc, self.s = sim, npc, sim.state
        code = self.code = language.CODES[1]
        self.s.cultures[code] = CultureState(code,"Lene",[],"",[],"",{})
        self.town = SettlementState("town","Oakmead",0,0,9,9,40,code,"","")
        self.s.settlements["town"] = self.town
        self.s.visited_settlements.append("town")
        npc.culture_id, npc.settlement_id = code, "town"
        npc.language_fluency = {code:100}
        sim.visible_tiles_set.add(pos_key(10,9,0))
        self.place = self.town, WorldPos(10,9), 1
        self.enterContext(patch.object(sim.settlement_physicalization,"board_at",return_value="town"))
        self.enterContext(patch("worldseed.systems.commission_offers.board_location",return_value=self.place))
        self.enterContext(patch("worldseed.ui.quest_board.board_location",return_value=self.place))
        self.page = board_text.notes(sim,self.town)[1]["sign:"+code]
        self.read = ExamineSignCommand(1,10,9,0,code,self.page.uid)

    def test_pinned_headline_and_whole_page_rolls_after_last_minute(self):
        page = self.page
        fields = page.visible(self.s)
        self.assertNotEqual(fields[1],page.fields[1])
        self.assertNotEqual(fields[2],page.fields[2])
        before = self.sim.clock.minute
        def animate(cmd,minutes,advance):
            self.assertEqual(cmd,self.read)
            self.assertEqual(minutes,page.minutes)
            self.assertEqual(self.s.language_attempts,0)
            advance(minutes)
            self.assertEqual(self.s.language_attempts,0)
        self.sim._action_progress_callback = animate
        with patch.object(language,"chance",return_value=100):
            reply = self.sim.execute(self.read)
        self.assertIn("Read in",reply.reading_notice)
        self.assertEqual(self.sim.clock.minute,before+page.minutes)
        self.assertEqual(self.s.language_attempts,len(set(page.keys())))
        self.assertEqual(set(page.keys()),set(self.s.player_vocabulary[self.code]))
        self.assertEqual(page.visible(self.s)[1:3],page.fields[1:3])

    def test_failures_interruption_and_forged_papers_do_not_grant_words(self):
        before = self.sim.clock.minute
        for uid in ("sign:fake","letter:fake","fake"):
            self.sim.execute(ExamineSignCommand(1,10,9,0,self.code,uid))
        self.assertEqual(self.sim.clock.minute,before)
        self.sim._action_progress_callback = lambda *a:None
        self.sim.execute(self.read)
        self.assertEqual(self.s.language_attempts,0)
        self.sim._action_progress_callback = None
        with patch.object(language,"chance",return_value=0):
            self.sim.execute(self.read)
        self.assertEqual(self.s.language_attempts,len(list(self.page.keys())))
        self.assertFalse(self.s.player_vocabulary.get(self.code))

    def test_understand_item_and_figures_before_prepayment(self):
        sim, state, code = self.sim,self.s,self.code
        self.town.wealth = 100
        job = Commission("posting","town","","","Oakmead","gather","core:bark","",
                         4,52,"The market needs more bark.","",sim.clock.minute,sim.clock.minute+2880)
        page = board_text.order(sim,job)
        line = page.visible(state)
        self.assertNotIn("Bark",line[1])
        self.assertNotIn("4",line[1])
        self.assertNotIn("52",line[3])
        cmd = CommissionCommand(1,"accept",job.uid)
        with patch.object(commissions,"offers",return_value=[job]):
            state.player_vocabulary[code] = ["bark"]
            self.assertIn("quantity",commissions.handle(sim,cmd))
            self.assertEqual(self.town.wealth,100)
            state.player_vocabulary[code] = [language.DIGITS[4]]
            self.assertIn("item",commissions.handle(sim,cmd))
            self.assertEqual(self.town.wealth,100)
            state.player_vocabulary[code].append("bark")
            self.assertIn("Accepted",commissions.handle(sim,cmd))
            self.assertEqual(self.town.wealth,48)

    def test_numbers_are_script_specific_and_round_trip_as_vocabulary(self):
        state,code = self.s,self.code
        digits = "00123456789"
        encrypted = language.translate(state,code,digits)
        self.assertEqual(len(set(encrypted)),10)
        self.assertFalse(any(c.isdigit() for c in encrypted))
        with patch.object(language,"chance",return_value=100):
            board_text.Paper("numbers",code,("","","",digits)).study(self.sim)
        self.assertEqual(language.translate(state,code,digits),digits)
        self.assertNotEqual(language.translate(state,language.CODES[2],digits),digits)
        raw = state.to_dict()
        self.assertNotIn("invalid player vocabulary",validate_sim_state(raw))
        self.assertEqual(language.figures(LivingWorldState.from_dict(raw),code,digits),digits)

    def test_job_read_checks_the_live_offer_and_studies_every_digit(self):
        sim = self.sim
        job = Commission("posting","town","","","Oakmead","gather","core:bark","",
                         4,52,"The market needs more bark.","",sim.clock.minute,sim.clock.minute+2880)
        read = ExamineSignCommand(1,10,9,0,self.code,job.uid)
        before = sim.clock.minute
        with patch("worldseed.systems.commission_offers.offers",return_value=()):
            sim.execute(read)
        self.assertEqual(sim.clock.minute,before)
        with patch("worldseed.systems.commission_offers.offers",return_value=(job,)), \
             patch.object(language,"chance",return_value=100):
            sim.execute(read)
        self.assertGreater(sim.clock.minute,before)
        self.assertTrue(board_text.can_claim(sim,job))
        page = board_text.order(sim,job)
        self.assertEqual(page.visible(sim.state),page.fields)
        self.assertTrue(all(language.knows(sim.state,self.code,language.DIGITS[n]) for n in [4,5,2,8]))

    def test_explicit_read_in_sheet_returns_to_same_notice_then_board(self):
        nav = NavigationStack(RouteState("world","Actions"))
        ctx = SimpleNamespace(sim=self.sim,player_id=1)
        term = SimpleNamespace(_floating_feature_shell=True)
        with patch.object(quest_board,"offers",return_value=()), \
             patch.object(quest_board,"select_menu",side_effect=[self.page.uid,None]), \
             patch("worldseed.ui.notice_paper.read_sheet",side_effect=["read",None]) as sheet:
            quest_board.choose_quest(ctx,term,nav)
        self.assertEqual(nav.depth,1)
        self.assertEqual(sheet.call_count,2)
        self.assertIn("Read in",sheet.call_args.args[2])
        self.assertGreater(self.s.language_attempts,1)

    def test_foreign_information_requires_fluency_but_threats_transfer_actual_coin(self):
        npc, sim = self.npc,self.sim
        npc.wealth = 30
        self.s.player_languages[self.code] = 39
        self.assertFalse(language.barrier(self.s,npc,"well"))
        self.assertIn("40%",language.barrier(self.s,npc,"work"))
        reply = sim.execute(ConverseCommand(1,npc.uid,"skills")).chat_reply
        self.assertIn("75%",reply)
        pack = sim.entities.get(1,Inventory)
        before = pack.count("core:copper_coin")
        with patch.object(sim,"player_attribute",return_value=99):
            reply = sim.execute(ConverseCommand(1,npc.uid,"threat")).chat_reply
        paid = 30 - npc.wealth
        self.assertGreater(paid,0)
        self.assertEqual(pack.count("core:copper_coin"),before+paid)
        self.assertIn(f"{paid} copper",reply)
        self.assertIn("understand your threat",reply)
