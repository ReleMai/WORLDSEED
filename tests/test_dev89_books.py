"""Physical copies, persistent lessons and page navigation."""
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import ReadBookCommand, SellCommand
from worldseed.systems import reading
from worldseed.systems.artifacts import transfer_inventory_metadata
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.household_goods import trade_books
from worldseed.systems.reading_manuals import marginalia, guide
from worldseed.systems.salvaging import SalvagingSystem
from worldseed.systems.state import BookState, CultureState, LivingWorldState
from worldseed.ui import book_reader
from worldseed.ui.session import NavigationStack, RouteState


class VolumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState(player_crafting_discovery_enabled=True)
        self.state.cultures["town"] = CultureState("town","Brae",[],"",[],"",{"water":"feer"})
        self.inv = Inventory()
        self.sim = Row(seed=b"reading", state=self.state, registry=self.registry, player_id=1,
                       crafting=CraftingSystem(self.state,self.registry), log=[],
                       entities=Row(get=lambda *_:self.inv))

    def add(self, key):
        info = reading.anthology().get(key)
        title = info["title"] if info else self.registry.recipes[key[7:]].name
        book = BookState(self.state.uid("book"),title,"Scribe",key,1,"town","player",reading.TRADE)
        self.state.books[book.uid] = book
        self.inv.add(reading.BOOK,1)
        return book

    def read(self, book):
        ok, note = reading.study(self.sim, ReadBookCommand(1,book_uid=book.uid))
        self.assertTrue(ok, note)

    def test_illustrated_catalog_ties_every_batch_to_actual_recipe(self):
        recipes = [r for r in self.registry.recipes.values()
                   if not r.knowledge and r.category != "misc_recovery" and r.outputs]
        self.assertEqual({r.id for r in recipes},set(marginalia()))
        self.assertGreaterEqual(len(set(marginalia().values())),300)
        rows = reading.anthology()
        self.assertGreaterEqual(len(rows),45)
        titles = [row["title"] for row in rows.values()] + [r.name for r in recipes]
        self.assertEqual(len(titles),len(set(titles)))
        self.assertEqual(len(rows),len(set(r["text"] for r in rows.values())))
        for r in recipes:
            text = guide(self.registry,r)
            self.assertIn(str(r.minutes)+" minutes", text)
            self.assertIn(marginalia()[r.id],text)
            for iid in r.outputs:
                self.assertIn(self.registry.items[iid].name,text)

    def test_registry_rewards_once_across_duplicated_physical_copies(self):
        # Read the full graded collection as a fluent speaker. Word checks on
        # novice players and complex-title locks have their own coverage.
        self.state.player_languages["town"]=100
        for key, row in reading.anthology().items():
            book = self.add(key)
            before = self.state.to_dict()
            self.assertIn(row["text"],reading.passage(self.sim, book))
            self.assertFalse(reading.has_read(self.state,book))
            self.assertEqual(before, self.state.to_dict())
            self.read(book)
            if row.get("skill"):
                skill = row["skill"]
                self.assertEqual(self.state.player_skills[skill],before["player_skills"][skill]+1)
            if row.get("language"):
                from worldseed.systems.language_books import exercise
                body, words = exercise(self.state,book,row)
                self.assertEqual(body,reading.passage(self.sim,book))
                self.assertGreaterEqual(len(words),3)
                self.assertTrue(all(word in body for word in words))
                self.assertNotIn("LOCAL WORDS",body)
            copy = self.add(key)
            self.assertTrue(reading.has_read(self.state,copy))
            earned = self.state.to_dict()
            self.read(copy)
            self.assertEqual(self.state.to_dict(),earned)
        self.assertEqual(len(reading.read_stories(self.state)),45)
        self.assertEqual(self.state.player_languages["town"],100)
        data = self.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(data).player_read_texts, self.state.player_read_texts)
        data["player_read_texts"] *= 2
        self.assertIn("invalid read texts",validate_sim_state(data))

    def test_legacy_saves_and_unnamed_ground_books(self):
        book = self.add("recipe:core:reclaim_plant_fiber")
        self.state.player_discovered_recipes.append("core:reclaim_plant_fiber")
        self.inv.add(reading.BOOK,1)
        reading.prepare_collection(self.sim)
        self.assertTrue(reading.has_read(self.state,book))
        self.assertEqual(len(reading.available(self.sim)),2)
        snapshot = self.state.to_dict()
        reading.prepare_collection(self.sim)
        self.read(book)
        self.assertEqual(snapshot,self.state.to_dict())
        self.inv.add(reading.BOOK,1)
        transfer_inventory_metadata(self.state,self.registry,{reading.BOOK:1},"ground:1,2,0","player",1,"Pickup")
        self.assertEqual(len(reading.available(self.sim)),3)

    def test_partial_transfers_and_salvage_spend_the_selected_copy(self):
        book = self.add("recipe:core:reclaim_plant_fiber")
        manual = self.add("recipe:core:cooked_meat")
        self.read(book)
        chosen = SellCommand(1,"market",reading.BOOK,1,manual.uid)
        self.assertTrue(reading.valid_transfer(self.sim,chosen))
        transfer_inventory_metadata(self.state,self.registry,{reading.BOOK:1},"player","container:s",1,
                                    "Store",book_uid=manual.uid)
        self.inv.remove(reading.BOOK,1)
        self.assertFalse(reading.valid_transfer(self.sim,chosen))
        self.assertFalse(reading.study(self.sim,ReadBookCommand(1,book_uid=manual.uid))[0])
        town = Row(uid="market")
        self.sim.institutions = Row(library_for_settlement=lambda _:None)
        trade_books(self.sim,town,1,buy=False,book_uid=book.uid)
        self.assertEqual(book.owner,town.uid)
        trade_books(self.sim,town,1,buy=True,book_uid=book.uid)
        self.assertTrue(reading.has_read(self.state,book))
        salvage = SalvagingSystem(self.state,self.registry)
        self.assertTrue(salvage.quick(reading.BOOK,self.inv,b"test",book_uid=book.uid)[0])
        self.assertNotIn(book.uid,self.state.books)
        self.assertIn(book.title,self.state.player_salvage_log[-1]["name"])
        self.assertEqual(manual.owner,"container:s")
        self.assertIn(book.knowledge,self.state.player_read_texts)
        new = self.add("recipe:core:reclaim_plant_fiber")
        self.assertTrue(salvage.begin_game(reading.BOOK,self.inv,b"test",book_uid=new.uid)[0])
        self.assertIn(new.title,salvage.session_view()["name"])
        self.assertNotIn(new.uid,self.state.books)

    def test_book_list_and_pager_keep_parent_selection(self):
        a = self.add("recipe:core:reclaim_plant_fiber")
        b = self.add("recipe:core:cooked_meat")
        nav = NavigationStack(RouteState("pack","Pack",7,2))
        before = nav.snapshot()
        self.sim.execute = lambda cmd:Row(reading_notice=reading.study(self.sim,cmd)[1])
        ctx = Row(sim=self.sim,player_id=1)
        with patch.object(book_reader,"select_menu",side_effect=[b.uid,None]), \
             patch.object(book_reader,"view_text") as view:
            book_reader.open_books(ctx, Row(mouse_ui=False), nav)
        self.assertIn(marginalia()["core:cooked_meat"],view.call_args.args[1])
        self.assertFalse(reading.has_read(self.state,a))
        self.assertTrue(reading.has_read(self.state,b))
        self.assertEqual(before,nav.snapshot())
        meta = {"count":2}
        book_reader.identify_stack(self.state,meta,"player")
        self.assertIn("Read",meta["description"])
        self.assertIn("Unread",meta["description"])
        keys = iter(["RIGHT","PGDN","LEFT","ESC"])
        term = Row(mouse_ui=True,screen=True,pg=Row(display=Row(flip=lambda:None)),read_key=keys.__next__)
        with patch("worldseed.ui.book_spread.draw_reader",return_value=1) as draw:
            book_reader._pages(term,nav,self.sim,b,"Read")
        self.assertEqual([c.args[3] for c in draw.call_args_list],[0,1,1,0])
        self.assertEqual(before,nav.snapshot())
