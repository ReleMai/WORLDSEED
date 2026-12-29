"""Physical manuscripts, language thresholds and input on both leaves."""
from copy import deepcopy
import os
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch

from tests.test_dev85_party import training_ground
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import ReadBookCommand
from worldseed.systems import language, language_books, reading
from worldseed.systems.interior_state import InteriorPlan
from worldseed.systems.reading_manuals import ESSAYS, marginalia
from worldseed.systems.state import BookState, ContainerState, LivingWorldState, PropertyState, SettlementState
from worldseed.ui import book_reader, book_plates, volume_slots
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.session import NavigationStack, RouteState


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.sim, *_ = training_ground(self)
        self.state = self.sim.state
        self.inv = self.sim.entities.get(1,Inventory)
        self.code = language.CODES[1]
        self.ctx = Row(sim=self.sim,player_id=1)

    def bind(self, key, code=""):
        uid = self.state.uid("book")
        title = reading.anthology().get(key,{}).get("title",key.split(":")[-1].replace("_"," "))
        book = BookState(uid,title,"Nell",key,1,"","player",code or self.code)
        self.state.books[uid] = book
        self.inv.add(reading.BOOK,1)
        return book

    def test_all_ten_languages_teach_every_word_on_real_pages(self):
        self.assertGreaterEqual(len(language.CODES),10)
        self.assertGreater(len(language.meanings()),500)
        for code in language.CODES:
            self.state.player_languages[code]=80
            covered=set()
            for key,row in reading.anthology().items():
                if not row.get("language"):
                    continue
                book=self.bind(key,code)
                body,terms=language_books.exercise(self.state,book,row)
                self.assertEqual(body,reading.passage(self.sim,book))
                pages = body.split(language_books.BREAK)
                self.assertGreaterEqual(len(pages),5)
                for page in pages[:2]:
                    self.assertTrue(set(language.TOKEN.findall(page)).intersection(terms))
                covered.update(terms.values())
            self.assertEqual(covered.intersection(language.meanings()),set(language.meanings()))

    def test_all_titles_extend_past_first_opening(self):
        works = list(reading.anthology()) + list(ESSAYS) + ["recipe:"+rid for rid in marginalia()]
        for key in works:
            book = self.bind(key,language.TRADE)
            body = reading.passage(self.sim,book)
            leaves = body.split(language_books.BREAK)
            self.assertGreaterEqual(len(leaves),3,key)
            if key.startswith("recipe:"):
                self.assertGreaterEqual(len(leaves),4,key)
                self.assertIn("THE APPRENTICE'S ORDER",body)
            self.assertGreater(len(body.split()),100,key)

    def test_untranslated_work_hides_titles_illustrations_and_all_rewards(self):
        for key in ("recipe:core:reclaim_plant_fiber", "story:the_potter_s_thumb", "story:the_tenth_oar",
                    "story:the_two_past_tenses","tech:steelmaking","knowledge:surveying"):
            book=self.bind(key)
            row=reading.anthology().get(key)
            need=language_books.requirement(book,row)
            self.state.player_languages[self.code]=need-1
            self.state.player_vocabulary[self.code]=["water","bread"]
            snapshot=deepcopy(self.state.to_dict())
            body=reading.passage(self.sim,book)
            self.assertNotIn(book.title,reading.label(self.state,book))
            self.assertNotIn("ONE BATCH",body)
            self.assertNotIn("minutes",body)
            self.assertFalse(any(c.isdigit() for c in body))
            if row:
                self.assertNotIn(row["text"],body)
            self.assertIsNone(book_plates.for_book(self.sim,book))
            items={reading.BOOK:dict(count=self.inv.count(reading.BOOK),unit_mass_kg=1,unit_volume_l=1)}
            volume_slots.add_slots(items,self.state,"player")
            self.assertNotIn(book.title,str(items["volume|"+book.uid]))
            with patch.object(self.sim,"execute",side_effect=AssertionError("unreadable preview committed")), \
                 patch("worldseed.ui.language_page.view_text") as view:
                book_reader.open_books(self.ctx,Row(mouse_ui=False),book_uid=book.uid)
                self.assertIn(body.replace("[[leaf]]",""),view.call_args.args[1])
            self.assertFalse(reading.study(self.sim,ReadBookCommand(1,"",book.uid))[0])
            self.assertFalse(reading.study(self.sim,ReadBookCommand(1,"",book.uid,"water"))[0])
            self.assertEqual(snapshot,self.state.to_dict())
            self.state.player_languages[self.code]=need
            self.assertTrue(reading.study(self.sim,ReadBookCommand(1,"",book.uid))[0])
            self.assertTrue(reading.has_read(self.state,book))
            other=self.bind(key,language.CODES[-1])
            self.assertFalse(reading.study(self.sim,ReadBookCommand(1,"",other.uid))[0])
            self.assertNotEqual(reading.passage(self.sim,other),reading.passage(self.sim,book))

    def test_existing_stock_only_migrates_unseen_printings_and_is_idempotent(self):
        s = self.state
        s.reading_edition=2
        s.settlements["town"]=SettlementState("town","Ash",0,0,1,2,40,"","","")
        row=reading.anthology()["story:the_tenth_oar"]
        for i in range(300):
            key=str(i)
            s.properties[key]=PropertyState(key,"town",key,"owner",50,5,3)
            plan=InteriorPlan(key,key,"door",1,2,0,8000,8000,version=5,function="archive",owner_uid="owner")
            if i>=200:
                plan.explored_cells=[1]
            s.interiors[key]=plan
            s.containers["indoor-storage:"+key]=ContainerState(key,1,2,0,"owner",18000,18000,{reading.BOOK:1},
                kind="property",settlement_id="town",profile_id="core:archive_bookcase",property_id=key,
                interior_space_id=key,interior_furniture_uid="shelf")
            uid="manual:"+key
            s.books[uid]=BookState(uid,row["title"],row["author"],row["id"],7,"","container:"+key,language.TRADE)
        held=self.bind("story:the_word_for_home",self.code)
        original=deepcopy(s.books)
        stock=deepcopy(s.containers)
        reading.prepare_collection(self.sim)
        self.assertGreaterEqual(len(set(b.language_id for b in s.books.values()).intersection(language.CODES)),8)
        self.assertEqual(original[held.uid],held)
        self.assertEqual(stock,s.containers)
        self.assertEqual(set(original),set(s.books))
        for i in range(200,300):
            uid="manual:"+str(i)
            self.assertEqual(original[uid],s.books[uid])
        self.assertEqual(s.reading_edition,3)
        saved=s.to_dict()
        self.assertNotIn("invalid reading edition",validate_sim_state(saved))
        restored=LivingWorldState.from_dict(saved)
        reading.prepare_collection(Row(state=restored))
        self.assertEqual(restored.books,s.books)
        saved["reading_edition"]=4
        self.assertIn("invalid reading edition",validate_sim_state(saved))

    @unittest.skipUnless(PygameTerminal.available(),"Pygame optional")
    def test_illustrated_timed_reader_finishes_before_vocabulary_and_manual_browsing(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy'))
        term=PygameTerminal(1280,800)
        term.enter()
        self.addCleanup(term.restore)
        term._timer_sim=self.sim
        term._local_sound=Mock()
        self.state.player_languages[self.code]=85
        book=self.bind('story:the_first_blue_thread')
        frames=[]
        draw=book_reader.ReadingProgress.draw
        def observe(progress, term, elapsed, total):
            draw(progress, term, elapsed, total)
            frames.append((elapsed,total,term._reading_spread))
            self.assertFalse(reading.has_read(self.state,book))
            self.assertFalse(any(key.startswith('BOOK:word:') for _,key in term._pointer_targets))
        def timer(cmd,minutes,advance):
            term.present_timed_action(cmd,minutes,advance,lambda:term.screen.fill((0,0,0)))
        self.sim._action_progress_callback=timer
        with patch.object(book_reader.ReadingProgress,'draw',observe):
            self.sim.execute(ReadBookCommand(1,book_uid=book.uid))
        self.assertTrue(reading.has_read(self.state,book))
        self.assertTrue(any(index==1 for index,_ in term._field_plates))
        self.assertEqual(frames[0][0],0)
        self.assertEqual(frames[-1][0],frames[-1][1])
        self.assertGreater(frames[-1][2],0)
        self.assertEqual(sorted(frames),frames)
        sounds=[call.args[0] for call in term._local_sound.play.call_args_list]
        self.assertEqual(sounds.count('paper'),len(set(f[2] for f in frames)))
        self.assertLessEqual(sounds.count('click'),1)
        term._local_sound=None
        before=deepcopy(self.state.to_dict())
        with patch.object(term,'read_key',side_effect=['UI_REDRAW','LEFT','RIGHT','ESC']), \
             patch.object(book_reader,'turn') as sound:
            book_reader.open_books(self.ctx,term,book_uid=book.uid)
        self.assertEqual(sound.call_count,2)
        self.assertEqual(before,self.state.to_dict())

    @unittest.skipUnless(PygameTerminal.available(),"Pygame optional")
    def test_both_leaves_later_pages_and_back_without_stale_targets(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER="dummy",SDL_AUDIODRIVER="dummy"))
        t=PygameTerminal(1280,800)
        t.enter()
        self.addCleanup(t.restore)
        nav=NavigationStack(RouteState("shelf","Shelf",8,6))
        original=nav.snapshot()
        book=self.bind("story:a_grammar_of_gifts")
        self.state.player_languages[self.code]=25
        actions=iter(("left","right","RIGHT","stale","extra","LEFT","ESC"))
        chosen=[]
        def click():
            step=next(actions)
            if step=="stale":
                self.assertFalse(any(token=="BOOK:word:give" for _,token in t._pointer_targets))
                return "BOOK:word:give"
            if step in ("left","right","extra"):
                targets=[(rect,token) for rect,token in t._pointer_targets if token.startswith("BOOK:word:")]
                if step=="left":
                    targets=[(r,k) for r,k in targets if r.centerx<t.screen.get_width()//2 and k=="BOOK:word:give"]
                if step=="right":
                    targets=[(r,k) for r,k in targets if r.centerx>t.screen.get_width()//2 and k=="BOOK:word:knife"]
                rect,key=next((r,k) for r,k in targets if k not in chosen)
                chosen.append(key)
                self.assertEqual(t._hit_token(rect.center),key)
                return key
            return step
        with patch.object(t,"read_key",click), patch.object(language,"chance",return_value=100):
            book_reader.open_books(self.ctx,t,nav,book_uid=book.uid)
        self.assertEqual(original,nav.snapshot())
        terms = language_books.exercise(self.state, book, reading.anthology()[book.knowledge])[1]
        self.assertEqual(self.state.player_vocabulary[self.code], list(terms.values()))
        self.assertEqual(len(chosen), 3)
        self.assertTrue(all(k.split(":")[-1] in terms.values() for k in chosen))
        self.assertEqual(self.state.language_attempts,0)
