"""The same teaching dictionary belongs to the speaker, notice and printed page."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import ConverseCommand, ExamineSignCommand
from worldseed.systems import language, language_lexicon, language_signs, language_talk
from worldseed.systems.state import CultureState, LivingWorldState, SettlementState, pos_key
from worldseed.ui.pygame_terminal import PygameTerminal


class Dictionaries(unittest.TestCase):
    def test_distinct_forms_and_semantics_independent_of_lookup_order(self):
        state = LivingWorldState()
        keys = language.meanings()
        self.assertEqual(len(set(keys)), 1000)
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(language.CODES), 10)
        self.assertEqual(set(language.NAMES), set(language_lexicon.profiles()))
        self.assertTrue(all(len(group) > 70 for group in language.categories().values()))
        self.assertGreater(sum(n > 0 for g in language_lexicon.lessons().values() for n in g.values()), 700)
        for words, _ in language_signs.PLAQUES.values():
            self.assertFalse(set(words.split()) - set(keys))
        for _, rows in language_talk.ACTIONS.values():
            self.assertFalse({key for key, _ in rows} - set(keys))
        heads = set()
        for code in language.CODES:
            get = lambda key: language.word(state, code, key)
            values = tuple(map(get, keys))
            self.assertEqual(len(set(values)), len(keys))
            self.assertFalse(set(values).intersection(keys))
            heads.add(get("water"))
            self.assertTrue(get("teacher").startswith(get("teach")))
            self.assertIn(get("river"), language.recite(state, code, "river"))
            language_lexicon.lexicon.cache_clear()
            self.assertEqual(tuple(map(get, reversed(keys))), values[::-1])
            phrase = "Müller's farewell! Éva’s village waits."
            self.assertFalse(set(language.TOKEN.findall(phrase)).intersection(
                language.TOKEN.findall(language.translate(state, code, phrase))))
        self.assertEqual(len(heads), 10)

    def test_word_order_in_connected_text_and_inflection_beyond_index(self):
        state = LivingWorldState()
        for code in language.CODES:
            name = language.name(state,code)
            profile = language_lexicon.profiles()[name]
            parts = {"S":"we","V":"sell","O":"the bread"}
            expected = " ".join(parts[role] for role in profile["order"])+"."
            self.assertEqual(language.phrase_order(code,"we sell the bread."),expected)
            book = language.word(state,code,"book")
            self.assertEqual(language.word(state,code,"books"), book+profile["endings"]["many"])
            translated = language.translate(state,code,"we sell the bread.")
            self.assertEqual(translated," ".join(
                language.word(state,code,w) for w in expected[:-1].split())+".")

    def test_all_words_persist_and_invalid_lists_rejected(self):
        state = LivingWorldState()
        for code in language.CODES:
            state.player_languages[code] = 100
            state.player_vocabulary[code] = list(language.meanings())
        raw = state.to_dict()
        self.assertNotIn("invalid player vocabulary", validate_sim_state(raw))
        self.assertEqual(state.player_vocabulary, LivingWorldState.from_dict(raw).player_vocabulary)
        raw["player_vocabulary"][code].append("water")
        self.assertIn("invalid player vocabulary", validate_sim_state(raw))


class Lessons(unittest.TestCase):
    def setUp(self):
        self.sim, _, self.npc, _ = training_ground(self)
        self.s = self.sim.state
        self.culture = cid = "culture:3:4"
        self.s.cultures[cid] = CultureState(cid,"Lene",[],"",[],"",{"water":"nirol"})
        self.town = SettlementState("town","Oakmead",0,0,9,9,40,cid,"","")
        self.s.settlements["town"] = self.town
        self.npc.settlement_id = "town"
        self.npc.culture_id = cid
        self.npc.occupation = "scholar"
        self.npc.traits = ["patient"]
        self.npc.language_fluency = {cid:100}
        self.npc.relationships["player"] = {"trust":0}
        self.code = language.for_town(self.s,self.town)

    def test_legacy_progress_and_speakers_survive_repeated_preparation(self):
        self.s.player_languages[self.culture] = 60
        language.prepare_speakers(self.s)
        self.assertEqual(language.for_town(self.s,self.town), self.culture)
        self.assertEqual(language.word(self.s,self.culture,"water"), "nirol")
        self.assertGreaterEqual(len(language.teaching_codes(self.s,self.npc)), 3)
        raw = deepcopy(self.s.to_dict())
        language.prepare_speakers(self.s)
        self.assertEqual(self.s.to_dict(),raw)
        restored = LivingWorldState.from_dict(raw)
        language.prepare_speakers(restored)
        self.assertEqual(restored.npcs[self.npc.uid].language_fluency,self.npc.language_fluency)
        self.assertEqual(restored.player_languages[self.culture],60)

    def test_board_teaches_checked_terms_in_each_language_only_at_board(self):
        key = pos_key(10,9,0)
        self.sim.visible_tiles_set.add(key)
        physical = self.sim.settlement_physicalization
        self.assertEqual(set(language_signs.editions(self.s,self.town,"board")),set(language.CODES))
        self.assertEqual(language_signs.editions(self.s,self.town,"inn"), (self.code,))
        with patch.object(physical,"board_at",return_value="town"), patch.object(language,"chance",return_value=100):
            self.assertEqual(len({language_signs.board_note(self.s, c)[0] for c in language.CODES}),10)
            for code in language.CODES:
                _, body = language_signs.board_note(self.s, code)
                words = language.TOKEN.findall(body.lower())
                result = self.sim.execute(ExamineSignCommand(1,10,9,0,code))
                self.assertIn(language.translate(self.s,code,body),result.reading_notice)
                self.assertEqual(self.s.player_vocabulary[code],words[:1])
            self.sim.execute(ExamineSignCommand(1,10,9,0,"culture:fake"))
        self.sim.execute(ExamineSignCommand(1,10,9,0,self.code))
        self.assertEqual(self.s.language_attempts,10)

    def test_board_supports_fluency_and_further_notebook_entries(self):
        self.sim.visible_tiles_set.add(pos_key(10,9,0))
        physical = self.sim.settlement_physicalization
        cmd = ExamineSignCommand(1,10,9,0,self.code)
        with patch.object(physical,"board_at",return_value="town"), patch.object(language,"chance",return_value=100):
            for _ in range(120):
                self.sim.execute(cmd)
        self.assertEqual(self.s.player_languages[self.code],100)
        self.assertEqual(len(self.s.player_vocabulary[self.code]),120)
        self.assertLessEqual(self.s.language_attempts,100)

    @unittest.skipUnless(PygameTerminal.available(),"Pygame optional")
    def test_notice_back_returns_to_mixed_board_then_world_actions(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy"))
        term = PygameTerminal(1000,700)
        term.enter()
        self.addCleanup(term.restore)
        ctx = SimpleNamespace(sim=self.sim,player_id=1,registry=self.sim.registry,entities=self.sim.entities)
        self.sim.visible_tiles_set.add(pos_key(10,9,0))
        term.read_key = unittest.mock.Mock(side_effect=["UI_SELECT:1","ESC","ESC"])
        self.s.visited_settlements.append("town")
        place = (self.town,WorldPos(10,9),1)
        with patch.object(self.sim.settlement_physicalization,"board_at",return_value="town"), \
             patch("worldseed.systems.commission_offers.board_location",return_value=place), \
             patch("worldseed.ui.quest_board.board_location",return_value=place), \
             patch("worldseed.ui.quest_board.offers",return_value=()), \
             patch.object(app,"_select",side_effect=["town_board",None]) as actions:
            app._world_context_menu(ctx,term,WorldPos(10,9))
        self.assertNotIn("read_sign", dict(actions.call_args.args[2]))
        self.assertEqual(actions.call_count,2)
        self.assertEqual(term.read_key.call_count,3)
        self.assertEqual(self.s.language_attempts,0)  # The explicit Read button starts study.

    def test_teaching_validates_speaker_and_reaches_mastery(self):
        unknown = next(code for code in language.CODES if code!=self.code)
        speak = lambda code, topic: self.sim.execute(ConverseCommand(
            1,self.npc.uid,"study:"+topic+":"+code)).chat_reply
        self.assertIn("no such",speak(unknown,"Greetings"))
        self.assertIn("no such",speak(self.code,"Unlisted"))
        self.assertEqual(self.s.language_attempts,0)
        with patch.object(language,"chance",return_value=100):
            for _ in range(10):
                for topic in language.categories():
                    if language.level(self.s,self.code)==100:
                        break
                    self.assertIn("=",speak(self.code,topic))
                self.sim.clock.minute += 180
        self.assertEqual(self.s.player_languages[self.code],100)
        self.assertEqual(len(set(self.s.player_vocabulary[self.code])),self.s.language_attempts)
        self.assertFalse(language.knows(self.s,self.code,"unfamiliar"))
        previous = self.s.language_attempts
        points = deepcopy(self.s.player_skill_checks)
        with patch.object(language,"chance",side_effect=AssertionError("no roll after mastery")):
            self.assertIn("notes",speak(self.code,"Greetings"))
            for meaning in language.meanings():
                language.check(self.sim,self.code,meaning,0,"book")
        self.assertEqual(self.s.language_attempts,previous)
        self.assertEqual(self.s.player_skill_checks,points)
        self.assertEqual(set(self.s.player_vocabulary[self.code]),set(language.meanings()))
        self.assertTrue(language.knows(self.s,self.code,"plate"))
        before = deepcopy(self.s.to_dict())
        self.assertIn("no such",speak(self.code,"Greetings"))
        self.assertEqual(before,self.s.to_dict())

    @unittest.skipUnless(PygameTerminal.available(),"Pygame optional")
    def test_language_topic_backtracking_preserves_parent(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy"))
        t = PygameTerminal(1000,700)
        t.enter()
        self.addCleanup(t.restore)
        ctx = SimpleNamespace(sim=self.sim,player_id=1,registry=self.sim.registry,entities=self.sim.entities)
        frames = []
        def draw(mode,title,rows,selected,**kw):
            frames.append((kw["data"]["topic"],[r.key for r in rows],selected))
        t.present_feature_menu = draw
        commands = iter(("languages","tongue:"+self.code,"ESC","ESC","ESC"))
        def key():
            choice = next(commands)
            return choice if choice=="ESC" else "UI_SELECT:"+str(frames[-1][1].index(choice))
        t.read_key = key
        before = deepcopy(self.s.to_dict())
        app._talk_action(ctx,t,self.npc.uid)
        self.assertEqual([r[0] for r in frames],["chat","languages","vocabulary","languages","chat"])
        self.assertEqual(frames[-1][2],frames[0][1].index("languages"))
        self.assertEqual(before,self.s.to_dict())
