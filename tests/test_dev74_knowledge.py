"""Acquiring testimony changes what the player knows, never the terrain."""
from unittest import TestCase
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_dialogue_tree_navigation as navigation
from tests.test_dev22_atlas import fixture as atlas_fixture
from worldseed.app import _conversation_menu, _ledger_rows
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import place_knowledge as places
from worldseed.systems.npc_knowledge import NPCKnowledgeSystem
from worldseed.systems.state import LivingWorldState, SettlementState, TradeRouteState
from worldseed.ui.atlas_map import read_prepared_settlement_detail
from worldseed.world.atlas import read_atlas


class KnowledgeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        navigation.DialogueTreeNavigationTests.setUpClass()

    def setUp(self):
        self.sim, self.speaker, self.ctx = navigation.DialogueTreeNavigationTests().fixture()
        self.state = self.sim.state
        self.town = town = SettlementState("settlement:other", "Foxhill", 0, 0, 237, 208, 9999,
                                          "c", "r", "secret faction", stocks={"core:wood": 7654})
        self.state.settlements[town.uid] = town
        self.route = TradeRouteState("road", self.speaker.settlement_id, town.uid, 100, 55, 3, toll_copper=7)
        self.state.trade_routes["road"] = self.route
        self.knowledge = NPCKnowledgeSystem(self.state, self.sim.registry)
        self.sim._conversation_target = lambda uid: self.speaker if uid == self.speaker.uid else None
        self.inventory = self.sim.entities.get(1, Inventory)

    def ask(self):
        snapshot = self.state.to_dict()
        reply, facts = self.knowledge.answer(self.speaker, "routes")
        self.assertEqual(snapshot, self.state.to_dict())
        self.knowledge.disclose(facts)
        return reply

    def test_read_only_faction_report_requires_personal_visits_for_town_beliefs(self):
        from worldseed.ui.screens import _known_religion_ids
        view = SimpleNamespace(state=self.state, known_settlements=lambda: [self.town],
                               known_npcs=lambda: [])
        self.state.discovered_settlements.append(self.town.uid)
        before = self.state.to_dict()
        self.assertEqual(_known_religion_ids(view), set())
        self.assertEqual(self.state.to_dict(), before)
        self.state.visited_settlements.append(self.town.uid)
        self.assertEqual(_known_religion_ids(view), {self.town.religion_id})

    def test_rumor_directions_chart_and_visit_have_different_map_authority(self):
        td, db, world, atlas = atlas_fixture()
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        atlas.state = self.state
        atlas.known_settlements = lambda: [self.state.settlements[k] for k in self.state.discovered_settlements]
        atlas.visited_settlement_ids = lambda: set(self.state.visited_settlements)
        atlas.discovered_tiles_set.clear()
        uid = self.town.uid

        def marker(kind, x, y):
            before = self.state.to_dict()
            view = read_atlas(atlas, span=512)
            self.assertEqual(list(view.cells()), [])
            spot, = [m for m in view.markers if m.uid == uid]
            self.assertEqual((spot.kind, spot.x, spot.y), (kind, x, y))
            if kind != "city":
                for secret in ("9999", "7654", "secret faction", "population"):
                    self.assertNotIn(secret, spot.detail)
                self.assertIsNone(read_prepared_settlement_detail(atlas, uid))
            self.assertEqual(before, self.state.to_dict())
            return spot.detail

        self.assertIn("heard of Foxhill", self.ask())
        self.assertNotIn(uid, self.state.discovered_settlements)
        self.assertNotIn("toll", marker("rumor", 192, 192))
        self.speaker.occupation = "merchant"
        self.assertIn("toll 7c", self.ask())
        self.assertIn(uid, self.state.discovered_settlements)
        self.route.toll_copper = 29
        self.state.clock_minute += 7 * 1440
        detail = marker("directions", 240, 208)
        self.assertIn("outdated", detail)
        self.assertIn("toll 7c", detail)
        self.inventory.add("core:copper_coin", 5)
        places.buy_chart(self.sim, self.speaker.uid, self.inventory)
        self.speaker.occupation = "farmer"
        self.ask()
        self.assertNotIn(uid, self.state.visited_settlements)
        self.assertIn("toll 29c", marker("chart", 237, 208))
        self.state.visited_settlements.append(uid)
        self.assertIn("9999", marker("city", 237, 208))

    def test_identification_and_payment_precede_chart_and_cannot_charge_twice(self):
        self.speaker.occupation = "merchant"
        wealth = self.speaker.wealth
        def buy():
            return places.buy_chart(self.sim, self.speaker.uid, self.inventory)
        self.assertIn("No money", buy())
        self.assertFalse(self.state.place_reports)
        self.inventory.add("core:copper_coin", 10)
        self.state.introduced_npcs.clear()
        self.assertIn("No merchant", buy())
        self.state.introduced_npcs.append(self.speaker.uid)
        self.assertIn("Paid 5c", buy())
        self.assertIn("already", buy())
        self.assertEqual(self.speaker.wealth, wealth + 5)
        self.assertEqual(self.inventory.items["core:copper_coin"], 5)

    def test_trust_crime_and_familiarity_constrain_testimony(self):
        self.speaker.relationships["player"]["trust"] = 2
        self.assertNotIn("Foxhill", self.ask())
        self.speaker.relationships["player"] = {"trust": 20}
        self.assertNotIn("Foxhill", self.ask())
        self.speaker.occupation = "guard"
        self.state.player_crime_heat[self.speaker.settlement_id] = 40
        self.assertNotIn("Foxhill", self.ask())
        self.state.player_crime_heat.clear()
        self.assertIn("Foxhill", self.ask())
        self.assertEqual(self.state.place_reports[self.town.uid]["kind"], "directions")

    def test_job_lesson_is_a_station_clue_without_recipe_unlock(self):
        for process in self.sim.registry.settlement_processes.values():
            self.speaker.occupation = process.occupation
            self.speaker.assigned_process_id = process.id
            reply, facts = self.knowledge.answer(self.speaker, "skills")
            if "hint" in facts:
                break
        self.assertIn("hint", facts)
        self.assertFalse(self.state.player_crafting_hints)
        self.knowledge.disclose(facts)
        self.knowledge.disclose(facts)
        self.assertEqual(self.state.player_crafting_hints, [facts["hint"]])
        self.assertNotIn(process.recipe_id, self.state.player_discovered_recipes)

    def test_guard_patrol_and_trader_service_intelligence_stay_specific_to_role(self):
        self.route.patrol_strength = 10
        self.town.faction_id = self.speaker.faction_id
        self.town.resource_specializations = ["fishing"]
        self.town.healer_capacity = 2
        self.speaker.occupation = "guard"
        answer = self.ask()
        self.assertIn("patrols", answer)
        self.assertIn("under our faction", answer)
        self.assertNotIn("healing", answer)
        self.speaker.occupation = "merchant"
        answer = self.ask()
        self.assertIn("healing", answer)
        self.assertIn("fishing", answer)
        self.assertNotIn("patrols", answer)

    def test_history_and_reports_round_trip_with_old_save_defaults_and_validation(self):
        self.ask()
        for i in range(70):
            places.remember(self.state, self.speaker, "routes", "Roads", str(i), i)
        raw = self.state.to_dict()
        loaded = LivingWorldState.from_dict(raw)
        self.assertEqual(loaded.place_reports, self.state.place_reports)
        self.assertEqual(loaded.conversation_notes, self.state.conversation_notes)
        self.assertEqual(len(loaded.conversation_notes), 48)
        self.assertEqual(loaded.conversation_notes[0]["reply"], "22")
        self.assertTrue(places.valid_places(raw))
        raw["place_reports"][self.town.uid]["kind"] = "visited"
        self.assertIn("invalid place reports or conversation notes", validate_sim_state(raw))
        del raw["place_reports"], raw["conversation_notes"]
        legacy = LivingWorldState.from_dict(raw)
        self.assertFalse(legacy.place_reports)
        self.assertFalse(legacy.conversation_notes)

    def test_search_result_and_escape_restore_selection_without_learning(self):
        before = self.state.to_dict()
        select_search = lambda frame: f'UI_HOVER:{frame["rows"].index("find_topic")}'
        term = navigation.RecordingDialogueTerm(
            [select_search, "\r", "\r", "ESC", "ESC", "ESC"], capacity=20)
        term.present = lambda text: None
        with patch("worldseed.app.prompt_text", return_value="road"):
            _conversation_menu(self.ctx, term, self.speaker)
        final = term.frames[-1]
        self.assertEqual(final["data"]["topic"], "root")
        self.assertEqual(final["rows"][final["selected"]], "find_topic")
        self.assertTrue(any(f.get("data", {}).get("topic", "").startswith("area.") for f in term.frames))
        self.assertEqual(before, self.state.to_dict())

    def test_chart_from_area_menu_leaves_journal_entry_without_revealing_trade_ledger(self):
        self.speaker.occupation = "merchant"
        self.inventory.add("core:copper_coin", 5)
        self.sim.known_settlement_ids = lambda: set(self.state.discovered_settlements)
        def choose(key):
            return lambda frame: f'UI_HOVER:{frame["rows"].index(key)}'
        term = navigation.RecordingDialogueTerm(
            ["UI_ACTION:topic:area", choose("routes"), "\r", choose("chart"), "\r", "ESC", "ESC"],
            capacity=20)
        _conversation_menu(self.ctx, term, self.speaker)
        self.assertEqual([note["topic"] for note in self.state.conversation_notes], ["routes", "chart"])
        self.assertIn("Paid 5c", self.state.conversation_notes[-1]["reply"])
        self.assertEqual(self.state.place_reports[self.town.uid]["kind"], "chart")
        self.assertEqual(_ledger_rows(self.sim, "routes"), [])
        self.assertEqual(self.sim.clock.minute, 600)
