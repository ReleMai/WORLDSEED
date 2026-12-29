"""Household discovery, reading and one-time physical inventory allocation."""
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.sim.engine import Simulation
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.artifacts import transfer_inventory_metadata
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.household_goods import readable, supply_floor, trade_books
from worldseed.systems.housing import ask_home, investigate, note_entry
from worldseed.systems.interior_state import InteriorActor, InteriorFurniture, InteriorPlan, InteriorRect
from worldseed.systems.interiors import InteriorSystem, reachable_floor_piles
from worldseed.systems.npc_equipment import JOB_TOOLS, NPCEquipmentSystem, outfit
from worldseed.systems.property_intrusion import PropertyStorageSystem
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import ContainerState, LivingWorldState, NPCState, PropertyState, SettlementState
from worldseed.ui.housing_window import report, show
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.world.regional_plan import StructurePlanState


class HomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        state = self.state = LivingWorldState(player_crafting_discovery_enabled=True)
        self.town = SettlementState("town", "Hidden Town", 0, 0, 3, 3, 40, "culture", "religion", "faction")
        state.settlements["town"] = self.town
        n = self.npc = NPCState("person", "Anya", 29, "weaver", [], 0, 0, 0, "town", "faction",
                                home_id="home", workplace_id="mill")
        state.npcs[n.uid] = n
        self.site = StructurePlanState("home", "town", "core:house", "residence", entrance=(4, 5))
        state.properties["home"] = PropertyState("home", "town", "home", n.uid, 300, 7, 3, [n.uid])
        buildings = {"home":self.site, "mill":Row(function="weavery",destroyed=False)}
        self.inv = Inventory()
        sim = self.sim = Row(seed=b"homes", state=state, registry=self.registry,
                             _conversation_target=lambda uid,notify:state.npcs.get(uid),
                             settlement_physicalization=Row(structure_by_id=buildings.get),
                             entities=Row(get=lambda *_:self.inv), player_id=1, log=[],
                             _message=lambda text:sim.log.append(Row(message=text)))
        sim.crafting = CraftingSystem(state,self.registry)
        sim.property_storage = PropertyStorageSystem(state,self.registry,sim.seed,None,None)
        self.shelf = InteriorFurniture("shelf", "core:wall_shelf_piece", 1000, 1000, 1200, 1000)
        loom = InteriorFurniture("loom","core:loom_piece",2600,1000,1200,1000)
        self.plan = plan = InteriorPlan("interior:home","home","door",4,5,0,8000,8000,version=5,
                                      furniture=[self.shelf,loom],entry_x=4000,entry_y=7000)
        state.interiors[plan.uid] = plan
        state.interior_actors["player"] = InteriorActor(plan.uid, 1850, 2450)
        self.store = ContainerState("s",4,5,0,n.uid,18000,18000,kind="property",name="Bookshelf",
                                    profile_id="core:archive_bookcase",interior_furniture_uid="shelf",
                                    interior_space_id=plan.uid,settlement_id="town",property_id="home")
        state.containers["indoor-storage:s"] = self.store
        sim.interiors = InteriorSystem(sim)
        self.bindings = {"shelf":self.store}

    def test_newcomers_receive_all_supported_work_kits_once_and_keep_them_in_inventory(self):
        self.assertLessEqual(set(SettlementPopulationBinder.WORK_FUNCTIONS), set(JOB_TOOLS))
        npcs = [NPCState(str(i), "Test", 34, job, [], 4, 6, 0, "town", "faction")
                for i, job in enumerate(sorted(JOB_TOOLS))]
        npcs.append(NPCState("child", "Child", 4, "child", [], 0, 0, 0, "town", "faction"))
        equipment = NPCEquipmentSystem(self.state,self.registry)
        equipment.provision_settlement(self.town,npcs,activation=True)
        self.assertEqual(set(npcs[-1].equipment), {"shirt","legs","left_foot","right_foot"})
        for npc in npcs:
            self.assertEqual(set(npc.equipment), set(outfit(npc)))
            self.assertFalse(Counter(npc.equipment.values()) - Counter(npc.inventory))
            self.assertEqual((npc.wealth,npc.outfitted), (20,1 if npc.age<16 else 2))
        lost = npcs[0].equipment.pop("body")
        del npcs[0].inventory[lost]
        before = self.state.to_dict()
        equipment.provision_settlement(self.town,npcs,activation=True)
        self.assertEqual(before,self.state.to_dict())
        self.assertNotIn("body",npcs[0].equipment)

    def test_read_only_unknown_then_conversation_and_entry(self):
        before = self.state.to_dict()
        unknown = report(self.sim,"home",self.site)
        self.assertNotIn("Anya",str(unknown))
        self.assertNotIn("weaver",str(unknown).lower())
        self.assertNotIn("Bookshelf",str(unknown))
        self.assertIn("Introduce",ask_home(self.sim,self.npc.uid))
        self.assertEqual(before,self.state.to_dict())
        note_entry(self.sim,self.plan)
        self.assertIn("Private household",str(report(self.sim,"home",self.site)))
        self.state.introduced_npcs = self.state.discovered_npcs = [self.npc.uid]
        self.assertIn("weaver",ask_home(self.sim,self.npc.uid))
        investigate(self.sim,"loom")
        saved = self.state.to_dict()
        data = report(self.sim,"home",self.site)
        self.assertIn("Anya",str(data["tabs"]["owner"]))
        self.assertIn("Weavery",str(data["tabs"]["work"]))
        self.assertIn("loom",str(data["tabs"]["work"]).lower())
        self.assertEqual(saved, self.state.to_dict())

    def test_book_requires_clear_reach_lock_and_literacy_and_teaches_one_recipe(self):
        supply_floor(self.sim,self.plan,self.bindings)
        self.assertEqual(len(self.state.books),1)
        read = lambda:Simulation._read_book(self.sim,app.ReadBookCommand(1,"shelf"))
        self.store.locked=True
        read()
        self.assertFalse(self.state.player_discovered_recipes)
        investigate(self.sim,"shelf")
        self.assertNotIn("Parchment",str(report(self.sim,"home")))
        self.store.locked=False
        self.plan.walls.append(InteriorRect(0,2190,8000,100))
        self.assertFalse(readable(self.sim,"shelf"))
        self.plan.walls.clear()
        # This seeded manual has been a Talaki import since edition three.
        self.assertFalse(read())
        self.assertIn("Requires 50%", self.sim.log[-1].message)
        self.state.player_languages[self.state.books["manual:s"].language_id] = 50
        self.state.player_literacy=33
        read()
        self.assertEqual(self.state.player_literacy,35)
        self.assertFalse(self.state.player_discovered_recipes)
        read()
        read()
        rid = next(iter(self.state.books.values())).knowledge[7:]
        self.assertEqual(self.state.player_discovered_recipes,[rid])
        self.assertEqual(self.state.player_unseen_recipes,[rid])
        self.assertEqual(self.store.items["core:book"],1)

    def test_book_transfer_and_last_seen_contents_round_trip_without_refill(self):
        supply_floor(self.sim,self.plan,self.bindings)
        investigate(self.sim,"shelf")
        observations = report(self.sim,"home")["tabs"]["belongings"]
        self.assertIn("Parchment",str(observations))
        self.store.items.clear()
        self.inv.add("core:book",1)
        transfer_inventory_metadata(self.state,self.registry,{"core:book":1},"container:s","player",1,"Taken")
        self.state.player_languages[self.state.books["manual:s"].language_id] = 50
        Simulation._read_book(self.sim, app.ReadBookCommand(1))
        self.assertTrue(self.state.player_discovered_recipes)
        self.assertFalse(readable(self.sim,"shelf"))
        self.assertEqual(observations,report(self.sim,"home")["tabs"]["belongings"])
        self.assertTrue(self.plan.piles)
        pile = self.plan.piles[0]
        self.assertIn(pile,reachable_floor_piles(self.plan,InteriorActor(self.plan.uid,pile.x,pile.y)))
        self.plan.piles.clear()
        restored=LivingWorldState.from_dict(self.state.to_dict())
        floor=restored.interiors[self.plan.uid]
        self.sim.state=restored
        before=restored.to_dict()
        supply_floor(self.sim,floor,{"shelf":restored.containers["indoor-storage:s"]})
        self.assertEqual(before,restored.to_dict())
        self.assertEqual(report(self.sim,"home")["tabs"]["belongings"],observations)

    def test_batch_book_trade_keeps_ownership_and_library_capacity(self):
        supply_floor(self.sim,self.plan,self.bindings)
        book = next(iter(self.state.books.values()))
        book.owner = "player"
        self.state.books["second"] = replace(book,uid="second")
        library = Row(uid="library",book_uids=[],capacity=1)
        self.sim.institutions = Row(library_for_settlement=lambda _:library)
        trade_books(self.sim,self.town,2,buy=False)
        self.assertEqual({b.owner for b in self.state.books.values()},{"town","library"})
        self.assertEqual(len(library.book_uids),1)
        trade_books(self.sim,self.town,2,buy=True)
        self.assertEqual({b.owner for b in self.state.books.values()},{"player"})
        self.assertEqual(library.book_uids,[])

    def test_notes_are_bounded_and_legacy_fields_optional(self):
        supply_floor(self.sim,self.plan,self.bindings)
        investigate(self.sim,"shelf")
        raw = self.state.to_dict()
        raw["casing_intel"]["home"]["storage_notes"]["s"]["locked"] = True
        self.assertIn("invalid household notes: home",validate_sim_state(raw))
        for field in ("storage_notes", "household_notes"):
            del raw["casing_intel"]["home"][field]
        del raw["interiors"][self.plan.uid]["household_supplied"]
        del raw["npcs"][self.npc.uid]["outfitted"]
        state = LivingWorldState.from_dict(raw)
        self.assertEqual(state.casing_intel["home"].storage_notes,{})
        self.assertFalse(state.interiors[self.plan.uid].household_supplied)
        self.assertEqual(state.npcs[self.npc.uid].outfitted,0)

    def test_terminal_tabs_reflow_and_pop_one_route_at_a_time(self):
        nav = NavigationStack(RouteState("context","Context",2,0))
        frames = []
        keys = iter(["2","ESC","ESC"])
        term = Row(size=lambda:(39,14),present=frames.append,read_key=lambda:next(keys))
        show(term,self.sim,nav,"home",site=self.site)
        self.assertEqual(nav.current.selected,2)
        self.assertEqual(nav.depth,1)
        self.assertTrue(any("Workplace" in frame for frame in frames))
        self.assertTrue(all(len(line)<=39 for frame in frames for line in frame.splitlines()))
        self.assertTrue(all(len(frame.splitlines())<=14 for frame in frames))

    def test_no_generated_contents_for_player_owned_or_tampered_storage(self):
        self.state.properties["home"].owner_uid="player"
        supply_floor(self.sim,self.plan,self.bindings)
        self.assertEqual(self.store.items,{})
        self.assertFalse(self.plan.piles)
        self.state.properties["home"].owner_uid="town"
        self.store.picked=True
        supply_floor(self.sim,self.plan,self.bindings)
        self.assertFalse(self.store.items)

    def test_shelf_menu_is_observational_and_a_removed_store_cannot_be_read(self):
        supply_floor(self.sim,self.plan,self.bindings)
        before=self.state.to_dict()
        with patch.object(app,"_select",return_value=None) as select:
            app._interior_context_menu(Row(sim=self.sim,player_id=1),object(),1700,1500)
        self.assertIn("recipe book",dict(select.call_args.args[2])["read_here"])
        self.assertEqual(before,self.state.to_dict())
        del self.state.containers["indoor-storage:s"]
        self.assertFalse(readable(self.sim,"shelf"))

    def test_tabs_keep_parent_selection_and_do_not_offer_broken_exit(self):
        nav=NavigationStack(RouteState("context","Context",3,2))
        pages=[]
        keys=iter(["UI_SELECT:1","UI_SELECT:2","ESC"])
        term=Row(size=lambda:(80,30),read_key=lambda:next(keys),
                 present_feature_menu=lambda *a,**k:pages.append(k["data"]["active"]))
        before=self.state.to_dict()
        show(term,self.sim,nav,"home",site=self.site)
        self.assertEqual(pages,["owner","work","belongings"])
        self.assertEqual((nav.depth,nav.current.selected,nav.current.scroll),(1,3,2))
        with patch.object(app,"_select",return_value=None) as select:
            app._interior_context_menu(Row(sim=self.sim,player_id=1),term,1700,1500)
        rows=dict(select.call_args.args[2])
        self.assertIn("housing",rows)
        self.assertNotIn("exit",rows)
        self.assertEqual(before,self.state.to_dict())
