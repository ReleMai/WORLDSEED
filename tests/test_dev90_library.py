"""Library editions preserve stock and ownership and respect individual text identity."""
from copy import deepcopy
import os
import re
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.visuals import VisualRegistry
from worldseed.systems import reading
from worldseed.systems.household_goods import supply_floor
from worldseed.systems.interior_state import InteriorFurniture, InteriorPlan
from worldseed.systems.reading_manuals import ESSAYS, marginalia
from worldseed.systems.state import BookState, CasingIntelState, ContainerState, LivingWorldState, PropertyState, SettlementState
from worldseed.ui.book_engraving import EMBLEMS
from worldseed.ui.book_plates import for_book
from worldseed.ui.book_spread import draw_reader
from worldseed.ui.pygame_terminal import PygameTerminal


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = s = LivingWorldState(reading_edition=1)
        self.inv = Inventory()
        self.sim = Row(state=s,registry=self.registry,seed=b'library',player_id=1,entities=Row(get=lambda *_:self.inv))
        s.settlements["town"] = SettlementState("town","Ash",0,0,1,2,40,"culture","faith","kingdom")
        s.properties["hall"] = PropertyState("hall","town","hall","owner",50,5,3)
        s.interiors["floor"] = self.floor = InteriorPlan("floor","hall","door",1,2,0,8000,8000,
                                                        version=5,function="archive",owner_uid="owner")
        self.floor.furniture.append(InteriorFurniture("shelf","core:wall_shelf_piece",1000,1000,1200,1000))
        self.store = ContainerState("case",1,2,0,"owner",18000,18000,{"core:book":1},kind="property",
                                    settlement_id="town",profile_id="core:archive_bookcase",property_id="hall",
                                    interior_space_id="floor",interior_furniture_uid="shelf")
        s.containers["indoor-storage:case"] = self.store
        self.book = BookState("manual:case","Old guide","Local guild","recipe:core:reclaim_plant_fiber",7,"culture","container:case")
        s.books[self.book.uid] = self.book

    def test_existing_unseen_archive_is_curated_once_without_inventory_changes(self):
        state = self.state
        repeat = deepcopy(state)
        reading.prepare_collection(self.sim)
        self.assertEqual(state.reading_edition,3)
        self.assertIn(self.book.knowledge,reading.anthology())
        self.assertEqual(repeat.containers,state.containers)
        self.assertEqual(repeat.settlements,state.settlements)
        self.assertEqual(repeat.books.keys(),state.books.keys())
        self.assertIs(self.book,state.books["manual:case"])
        self.sim.state=repeat
        reading.prepare_collection(self.sim)
        self.assertEqual(repeat.books,state.books)
        save=state.to_dict()
        self.assertNotIn("invalid reading edition",validate_sim_state(save))
        self.sim.state=LivingWorldState.from_dict(save)
        reading.prepare_collection(self.sim)
        self.assertEqual(save,self.sim.state.to_dict())

    def test_touched_copies_and_homes_keep_their_original_book(self):
        s=self.state
        for key in ("held","read","inspected","tampered","owned","copied","moved","damaged","visited"):
            with self.subTest(case=key):
                state=self.sim.state=deepcopy(s)
                shelf=state.containers["indoor-storage:case"]
                book=state.books["manual:case"]
                if key=="held":book.owner="player"
                if key=="read":state.player_read_texts=[reading.text_key(book)]
                if key=="inspected":state.casing_intel["hall"]=CasingIntelState("hall","town",storage_uids=["case"])
                if key=="tampered":shelf.last_tampered_minute=1
                if key=="owned":state.properties["hall"].owner_uid="player"
                if key=="copied":state.books["copy"]=BookState("copy","Copy","Writer",book.knowledge,9,"culture","library",copied_from_uid=book.uid)
                if key=="moved":book.owner="container:elsewhere"
                if key=="damaged":book.condition=76
                if key=="visited":state.interiors["floor"].explored_cells=[3]
                before=deepcopy(state.books)
                reading.prepare_collection(self.sim)
                self.assertEqual(state.books,before)

    def test_new_archive_finds_non_manual_title_and_never_refills(self):
        self.state.books.clear()
        self.store.items.clear()
        self.floor.version=4
        supply_floor(self.sim,self.floor,{"shelf":self.store})
        self.assertTrue(any(b.knowledge.startswith("story:") for b in self.state.books.values()))
        self.assertEqual(self.store.items["core:book"],len(self.state.books))
        self.store.items.clear()
        supply_floor(self.sim,self.floor,{"shelf":self.store})
        self.assertFalse(self.store.items)

    def test_all_illustrations_resolve_and_every_lesson_has_its_own_prose(self):
        art=VisualRegistry.load_default()
        methods=set()
        for rid,text in marginalia().items():
            method=text.split("\n\n")[-1]
            self.assertIn("\n\n",text)
            methods.add(method)
            self.book.knowledge='recipe:'+rid
            plate=for_book(self.sim,self.book)
            self.assertIn(plate.subject,self.registry.recipes[rid].outputs)
            self.assertTrue(plate.materials,rid)
            for iid in (*plate.materials,plate.subject):
                self.assertIsNotNone(art.resolve(art.ref("items",iid)),iid)
        self.assertEqual(len(methods),len(marginalia()))
        for key in (*ESSAYS,*reading.anthology()):
            self.book.knowledge=key
            plate=for_book(self.sim,self.book)
            self.assertTrue(plate.scene)
            if plate.subject not in EMBLEMS:
                self.assertIsNotNone(art.resolve(art.ref("items","core:"+plate.subject)))
            row=reading.anthology().get(key)
            if row and row.get("language"):
                terms = re.findall(r"\{([a-z]+)\}",row["exercise"])
                self.assertGreaterEqual(len(set(terms)),3)
                self.assertNotIn("{",row["exercise"].format_map(dict.fromkeys(terms,"gloss")))

    @unittest.skipUnless(PygameTerminal.available(),'pygame-ce optional')
    def test_small_and_large_illustrated_spreads_reflow_without_text_loss(self):
        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy'))
        t=PygameTerminal(640,480)
        t.enter()
        self.addCleanup(t.restore)
        for dimensions in [(640,480),(1280,800)]:
            t._resize(*dimensions)
            for key in ('recipe:core:craft_compound_botanical_tonic',*reading.anthology(),*ESSAYS):
                self.book.knowledge=key
                text=reading.passage(self.sim,self.book)
                plate=for_book(self.sim,self.book)
                last=draw_reader(t,"Volume",text,plate=plate,leaf_breaks=True)
                for page in range(1,last+1):
                    draw_reader(t,"Volume",text,page,plate=plate,leaf_breaks=True)
                shown=" ".join(line for leaf in t._reading_leaves for _,line,_ in leaf)
                self.assertEqual(" ".join(shown.split())," ".join(text.replace("[[leaf]]","").split()))
                if not plate.scene:
                    self.assertEqual(len(t._reading_insets),2)
                for rect,_ in t._pointer_targets:
                    self.assertTrue(t.screen.get_rect().contains(rect))
