"""A spoken or written lesson must follow the same people, objects and discoveries."""
from copy import deepcopy
import os
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import ConverseCommand, ExamineSignCommand, ReadBookCommand
from worldseed.systems import conversation, language, language_books, reading
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect
from worldseed.systems.state import BookState, CultureState, LivingWorldState, SettlementState, pos_key
from worldseed.ui import book_reader, chat
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.session import NavigationStack, RouteState


def town(code):
    return CultureState(code,code.title(),[],"",[],"",{"water":"nirol","home":"dore" + code})


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.sim, self.guard, self.person, _ = training_ground(self)
        self.state = state = self.sim.state
        state.cultures.update(brae=town("brae"), mere=town("mere"))
        state.settlements["town"] = SettlementState("town","Oakmead",0,0,9,9,40,"brae","","")
        for actor in (self.person,self.guard):
            actor.culture_id = "brae"
            actor.settlement_id = "town"
            actor.language_fluency = {"brae":100}
            actor.relationships["player"] = {"trust":0}
        self.ctx = Row(sim=self.sim,player_id=1,registry=self.sim.registry,entities=self.sim.entities)
        self.inventory = self.sim.entities.get(1,Inventory)

    def speak(self, action, who=None):
        return self.sim.execute(ConverseCommand(1,(who or self.person).uid,action)).chat_reply

    def put_inside(self):
        plan = InteriorPlan("room","building","door",9,9,0,6000,5000,"Copper Lantern","inn")
        self.state.interiors[plan.uid] = plan
        self.sim.interiors._put_actor("player",InteriorActor(plan.uid,1200,1000))
        self.sim.interiors._put_actor(self.person.uid,InteriorActor(plan.uid,2200,1000))
        return plan

    def book(self, title="A Grammar of Gifts", culture="brae"):
        row = next(b for b in reading.anthology().values() if b["title"]==title)
        uid = self.state.uid("book")
        b = BookState(uid,title,"Nell",row["id"],1,culture,"player",language.TRADE)
        self.state.books[uid] = b
        self.inventory.add(reading.BOOK,1)
        return b

    def read(self, book, key=""):
        return reading.study(self.sim, ReadBookCommand(1,"",book.uid,key))

    def test_speech_uses_saved_roots_and_recalls_words_in_only_one_language(self):
        state = self.state
        before = deepcopy(state.to_dict())
        utterance = "Water, water! Is this your home?"
        first = language.translate(state,"brae",utterance)
        self.assertTrue(first.startswith("Nirol, nirol!"))
        self.assertNotEqual(first,language.translate(state,"mere",utterance))
        self.assertEqual(first,language.translate(LivingWorldState.from_dict(before),"brae",utterance))
        self.assertEqual(before,state.to_dict())
        state.player_vocabulary["brae"]=["water"]
        self.assertTrue(language.translate(state,"brae",utterance).startswith("Water, water!"))
        self.assertTrue(language.translate(state,"mere",utterance).startswith("Nirol"))
        state.player_languages["brae"]=language.FLUENT
        self.assertEqual(language.translate(state,"brae",utterance),utterance)

    def test_foreign_talker_cannot_leak_directions_through_command(self):
        before = deepcopy(self.state.to_dict())
        self.assertNotIn("Oakmead",self.speak("place"))
        self.assertNotEqual(conversation.greeting(self.sim,self.person),
                            conversation._greeting(self.sim,self.person))
        self.assertEqual(before,self.state.to_dict())
        self.person.language_fluency[language.TRADE]=90
        self.assertIn("Oakmead",self.speak("place"))
        self.person.language_fluency[language.TRADE]=10
        self.assertNotIn("Oakmead",self.speak("place"))
        self.state.player_languages["brae"]=100
        self.assertIn("Oakmead",self.speak("place"))

    def test_gesture_patience_trust_and_break_survive_save(self):
        self.person.traits=["suspicious"]
        self.guard.traits=["patient"]
        trust=lambda npc: npc.relationships["player"]["trust"]
        with patch.object(language,"chance",return_value=0):
            self.assertIn("Trust", self.speak("language:cup"))
            self.assertEqual(trust(self.person),-2)
            self.assertIn("slowly",self.speak("language:cup",self.guard))
            self.assertEqual(trust(self.guard),0)
            self.speak("language:road")
            self.speak("language:hands")
        reload=LivingWorldState.from_dict(self.state.to_dict())
        self.state.npcs[self.person.uid]=reload.npcs[self.person.uid]
        self.assertIn("break",self.speak("language:cup"))
        self.assertEqual(self.state.language_attempts,4)
        self.assertEqual(self.state.player_vocabulary,{})
        self.sim.clock.minute += 180
        with patch.object(language,"chance",return_value=100):
            self.assertIn("water",self.speak("language:cup"))
        self.assertEqual(self.state.player_vocabulary["brae"],["water"])

    def test_inside_uses_clear_speech_distance_and_actual_greeting(self):
        plan=self.put_inside()
        plan.walls.append(InteriorRect(1700,0,80,2000))
        self.speak("language:teach")
        self.assertFalse(self.state.language_attempts)
        plan.walls.clear()
        self.person.traits=["patient"]
        self.person.hunger=90
        opening=conversation.greeting(self.sim,self.person)
        with patch.object(language,"chance",return_value=100):
            self.speak("language:listen")
            word=self.state.player_vocabulary["brae"][0]
            self.assertIn(language.word(self.state,"brae",word),opening.lower())
            self.assertIn(word,conversation.greeting(self.sim,self.person).lower())
            self.assertIn("name",self.speak("language:teach"))
        self.assertGreater(self.state.player_languages["brae"],0)

    def test_sign_examination_requires_actual_visible_local_target(self):
        command=ExamineSignCommand(1,10,9)
        key=pos_key(10,9,0)
        before=self.state.language_attempts
        physical=self.sim.settlement_physicalization
        with patch.object(physical,"board_at",return_value="town"),patch.object(language,"chance",return_value=100):
            self.sim.visible_tiles_set.discard(key)
            self.sim.execute(command)
            self.sim.execute(ExamineSignCommand(1,20,9))
            self.assertEqual(self.state.language_attempts,before)
            self.sim.visible_tiles_set.add(key)
            self.assertIn("Brae",self.sim.execute(command).reading_notice)
            self.assertEqual(self.state.player_vocabulary["brae"],["town"])
            self.put_inside()
            self.sim.execute(command)
            self.assertEqual(self.state.language_attempts,before+1)

    def test_advanced_text_locked_before_progress_and_new_languages_recheck(self):
        b=self.book("The Two Past Tenses")
        before=deepcopy(self.state.to_dict())
        for _ in range(3):
            ok,note=self.read(b)
            self.assertFalse(ok)
            self.assertIn("45%",note)
        self.assertEqual(before,self.state.to_dict())
        self.state.player_languages["brae"]=45
        self.assertTrue(self.read(b)[0])
        foreign=self.book("The Two Past Tenses","mere")
        self.assertFalse(self.read(foreign)[0])
        self.assertFalse(self.read(foreign,"saw")[0])

    def test_whole_lesson_recall_duplicate_and_gone_copy(self):
        b=self.book("A Child's Directions")
        self.assertFalse(self.read(b,"river")[0])
        with patch.object(language,"chance",side_effect=AssertionError("No per-word roll for a full read")):
            self.assertTrue(self.read(b)[0])
        self.assertFalse(self.read(b,"coin")[0])
        terms = language_books.exercise(self.state, b, reading.anthology()[b.knowledge])[1]
        self.assertEqual(self.state.player_vocabulary["brae"], list(terms.values()))
        self.assertIn("river",self.state.player_vocabulary["brae"])
        self.assertGreater(self.state.player_languages["brae"],0)
        snapshot=deepcopy(self.state.to_dict())
        self.assertIn("known",self.read(b,"river")[1])
        self.assertEqual(snapshot,self.state.to_dict())
        b.owner="elsewhere"
        self.inventory.remove(reading.BOOK,1)
        self.assertFalse(self.read(b,"upstream")[0])
        self.assertEqual(self.state.language_attempts,0)

    def test_skill_bonus_and_progress_persist_with_bounded_valid_ledger(self):
        state=self.state
        lo=language.chance(self.sim,"brae",35)
        state.player_skills["linguistics"]=8
        self.assertGreater(language.chance(self.sim,"brae",35),lo)
        with patch.object(language,"chance",return_value=100):
            self.speak("language:cup")
        data=state.to_dict()
        restored=LivingWorldState.from_dict(data)
        self.assertEqual(restored.player_vocabulary,{"brae":["water"]})
        self.assertEqual(restored.language_attempts,1)
        self.assertEqual(restored.player_languages,state.player_languages)
        self.assertEqual(restored.player_skill_checks["linguistics"],1)
        self.assertEqual(restored.player_skill_checks["translation"],1)
        data["player_vocabulary"]["brae"].append("water")
        self.assertIn("invalid player vocabulary",validate_sim_state(data))
        data.pop("player_vocabulary")
        data.pop("language_attempts")
        self.assertEqual(LivingWorldState.from_dict(data).player_vocabulary,{})

    def test_pack_shows_requirements_and_terminal_study_preserves_parent(self):
        from worldseed.ui.volume_slots import add_slots
        b=self.book("The Word for Home")
        items={reading.BOOK:dict(count=1,unit_mass_kg=1,unit_volume_l=1)}
        add_slots(items,self.state,"player")
        self.assertIn("35%",items["volume|"+b.uid]["detail_lines"][1])
        self.state.player_languages["brae"]=36
        self.assertTrue(self.read(b)[0])
        vocabulary = list(self.state.player_vocabulary["brae"])
        self.assertIn("home", vocabulary)
        nav=NavigationStack(RouteState("pack","Pack",4,7))
        before=nav.snapshot()
        with patch("worldseed.ui.language_page.select_menu",side_effect=["open","home",None]), \
             patch("worldseed.ui.language_page.view_text") as view, \
             patch.object(language,"chance",return_value=100):
            book_reader._pages(Row(mouse_ui=False),nav,self.sim,b,"Lesson")
        self.assertIn("dorebrae",view.call_args.args[1])
        self.assertEqual(nav.snapshot(),before)
        self.assertEqual(self.state.player_vocabulary["brae"], vocabulary)

    @unittest.skipUnless(PygameTerminal.available(),"Pygame optional")
    def test_click_exact_printed_word_across_leaf_sizes_and_escape(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy"))
        term=PygameTerminal(640,480)
        term.enter()
        self.addCleanup(term.restore)
        b=self.book()
        self.state.player_languages["brae"]=12
        self.assertTrue(self.read(b)[0])
        nav=NavigationStack(RouteState("pack","Pack",7,3))
        before=nav.snapshot()
        for size,meaning in [((640,480),"give"),((1100,700),"knife")]:
            term._resize(*size)
            clicked=[]
            def key():
                if clicked:
                    return "ESC"
                tokens={tok:rect for rect,tok in term._pointer_targets}
                target="BOOK:word:"+meaning
                if target not in tokens:
                    self.assertIn("BOOK:later",tokens)
                    return "BOOK:later"
                rect=tokens[target]
                self.assertTrue(term.screen.get_rect().contains(rect))
                self.assertEqual(term._hit_token(rect.center),target)
                clicked.append(target)
                return target
            with patch.object(term,"read_key",key),patch.object(language,"chance",return_value=100):
                book_reader._pages(term,nav,self.sim,b,"New")
            self.assertEqual(nav.snapshot(),before)
            self.assertIn(meaning,self.state.player_vocabulary["brae"])

    @unittest.skipUnless(PygameTerminal.available(),"Pygame optional")
    def test_real_chat_opens_without_mutation_then_restores_normal_topics(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy"))
        t=PygameTerminal(800,600)
        t.enter()
        self.addCleanup(t.restore)
        t.read_key=lambda:"ESC"
        before=deepcopy(self.state.to_dict())
        app._talk_action(self.ctx,t,self.person.uid)
        self.assertEqual(before,self.state.to_dict())
        route=RouteState("chat","Chat")
        self.assertIn("language:cup",dict(chat.choices(self.sim,self.person,route)))
        self.state.player_languages["brae"]=100
        self.assertEqual(dict(chat.choices(self.sim,self.person,route)),chat.PURPOSES)
