"""A public question may disclose an address, never terrain or a free gift."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_dev90_chat
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.systems import language, personal_trade, place_knowledge, reading, town_directions
from worldseed.systems.exterior_memory import RememberedCell, RememberedShell
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.state import LivingWorldState
from worldseed.ui import atlas_map, chat, warrants
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.world.atlas import read_atlas
from worldseed.world.regional_plan import StructurePlanState


class TownStories(TestCase):
    def setUp(self):
        game = test_dev90_chat.ChatTests()
        self.addCleanup(game.doCleanups)
        game.setUp()
        self.game, self.sim, self.npc = game, game.sim, game.target
        self.state = self.sim.state
        self.physical = self.sim.settlement_physicalization
        self.physical.board_points["home"] = WorldPos(42,8)
        self.physical.bounty_points["home"] = WorldPos(9,10)
        self.npc.relationships["player"] = {}

    def test_dialogue_to_hud_pin_and_map_through_unexplored_ground(self):
        term = SimpleNamespace()
        actions = iter(("local","places","locate:board","locate:bakery",None))
        def menu(term,nav,rows,**kw):
            if key := next(actions):
                self.assertIn(key,dict(rows))
                return key
        before = set(self.sim.discovered_tiles_set)
        with patch.object(app,"_stack_menu",side_effect=menu):
            chat.speak(self.game.ctx,term,self.npc)
        self.assertEqual(before,self.sim.discovered_tiles_set)
        atlas_map.begin_atlas(term,self.sim)
        self.assertEqual(term._atlas_controls.pin,(42,8))
        self.assertEqual(term._atlas_controls.pin_label,"Work board")
        snapshot = deepcopy(self.state.to_dict())
        view = read_atlas(self.sim,(42,8),16)
        self.assertIsNone(view.terrain_at(42,8))
        marker, = [m for m in view.markers if m.kind=="landmark"]
        self.assertEqual((marker.name,marker.x,marker.y),("Work board",42,8))
        self.assertEqual(snapshot,self.state.to_dict())
        restored = LivingWorldState.from_dict(snapshot)
        self.assertEqual(restored.conversation_notes,self.state.conversation_notes)
        self.assertTrue(place_knowledge.valid_places(snapshot))
        damaged = deepcopy(snapshot)
        damaged["conversation_notes"][-1]["landmark"] = ["Fault",True,0]
        self.assertFalse(place_knowledge.valid_places(damaged))

    def test_active_public_site_selection_and_trust_limits(self):
        bakery = StructurePlanState("one","plan","bakery","bakery",[(16,9)],(15,9))
        ruin = StructurePlanState("two","plan","bakery","bakery",[(10,9)],(10,9),destroyed=True)
        field = StructurePlanState("three","plan","field","farm_field",[(17,10),(16,10)])
        plan = SimpleNamespace(structures=[ruin,bakery,field])
        with patch.object(self.physical,"skeleton_for",return_value=plan):
            self.assertIn("15, 9",self.game.ask("locate:bakery"))
            self.assertIn("16, 10",self.game.ask("locate:farm_field"))
            self.assertIn("9, 10",self.game.ask("locate:bounty"))
            self.assertNotIn("Map pin",self.game.ask("locate:residence"))
            self.npc.relationships["player"]["fear"] = 40
            self.assertNotIn("15, 9",self.game.ask("locate:bakery"))
        self.assertEqual(len([n for n in self.state.conversation_notes if n.get("landmark")]),3)

    def test_one_marker_per_observed_facade_prefers_observed_door(self):
        mem = self.state.exterior_memory
        shell = BuildingShell("bakery","home","bakery","test",((15,9),(16,9)),(16,9),
                              "door",0,"rectangular",(15,9,16,9))
        mem.remember((15,9,0),RememberedCell("core:grass",shell_key="known"),RememberedShell(shell))
        def seen():
            return [(m.x,m.y) for m in read_atlas(self.sim).markers if m.name=="Bakery"]
        self.assertEqual(seen(),[(15,9)])
        mem.remember((16,9,0),RememberedCell("core:grass",shell_key="known",door=("door",False)),RememberedShell(shell))
        self.assertEqual(seen(),[(16,9)])

    def test_empty_board_opens_an_actual_reader_and_restores_parent(self):
        nav = NavigationStack(RouteState("parent","Field"))
        root = nav.current
        with patch.object(warrants,"view_text") as view:
            reply = warrants.browse(self.game.ctx,object(),nav,"home")
        self.assertIn("no outstanding warrants",reply)
        self.assertIn(reply,view.call_args.args[1])
        self.assertIs(nav.current,root)

    def test_ink_care_remarks_receive_one_gain_then_require_time(self):
        self.npc.hunger = 80
        items = deepcopy(self.npc.inventory)
        options = dict(chat.choices(self.sim,self.npc,RouteState("rapport","Talk")))
        self.assertIn("rapport:hungry", options)
        self.assertIn("Trust +3",self.game.ask("rapport:hungry"))
        self.assertIn("again at",self.game.ask("rapport:hungry"))
        self.assertEqual(items,self.npc.inventory)
        self.assertIn("family",self.game.ask("bond"))
        self.npc.hunger = 0
        self.assertNotIn("rapport:hungry",dict(chat.choices(self.sim,self.npc,RouteState("rapport","Talk"))))

    def test_full_fluency_includes_the_lexicon_without_inflating_saves(self):
        code = language.CODES[0]
        self.state.player_languages[code] = 100
        before = deepcopy(self.state.to_dict())
        self.assertTrue(language.knows(self.state,code,"bread"))
        self.assertTrue(language.knows(self.state,code,language.DIGITS[1]))
        self.assertEqual(len(language.vocabulary(self.state,code)),1010)
        self.assertEqual(before,self.state.to_dict())
        self.assertFalse(language.knows(self.state,language.CODES[1],"bread"))

    def test_needed_gift_stays_first_on_refresh_and_reports_real_trust(self):
        self.npc.thirst, self.npc.hunger = 80, 0
        self.game.inv.add("core:bread", 1)
        self.game.inv.add("core:clean_water", 2)
        for _ in range(2):
            offers = personal_trade.offers(self.sim, self.npc, "gift")
            self.assertEqual(offers[0].item, "core:clean_water")
            route = RouteState("gift", "Offer", payload={"offers": offers})
            self.assertIn("Needed now", chat.choices(self.sim, self.npc, route)[0][1])
            before = self.npc.relationships["player"].get("trust", 0)
            text = self.game.ask("gift", "core:clean_water")
            delta = self.npc.relationships["player"]["trust"] - before
            self.assertIn(f"Trust +{delta}", text)

    def test_all_manuscripts_and_compiled_questions_have_text(self):
        stories = [row for row in reading.anthology().values() if not row.get("language")]
        self.assertGreaterEqual(len(stories),35)
        self.assertTrue(all(len(row["leaves"]) >= 3 for row in stories))
        for branch in town_directions.script().values():
            for row in branch["choices"].values():
                self.assertTrue(row["label"] and row["text"])
