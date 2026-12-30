"""Real chat routes, eligible heirs, household relief and the existing town title ledger."""
import sys
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from tests.test_dialogue_tree_navigation import RecordingDialogueTerm
from tests.test_family_kinship import fixture
from tools.blood_terrain.kinship import kinship_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import ConverseCommand
from worldseed.systems import conversation, family_links, kin_support, land_titles, language
from worldseed.systems.dialogue_tree import load_dialogue_tree
from worldseed.systems.family import SEASON
from worldseed.systems.family_estates import EstateLedger
from worldseed.systems.family_rules import SUPPORT, evaluate
from worldseed.systems.governance import GovernanceSystem
from worldseed.systems.personal_trade import COIN
from worldseed.systems.state import (CropPlot, DynastyState, HouseholdState, LivingWorldState,
                                     OfficeState, SettlementState, pos_key)
from worldseed.ui import chat, chat_threads
from worldseed.ui.session import RouteState
from worldseed.world.regional_plan import LandUseParcel


def assistance():
    sim = fixture((70, 45, 40, 21))
    elder, spouse, person, child = sim.actors
    for n in sim.actors:
        n.family_uid = "home:" + n.uid
        sim.state.households[n.family_uid] = HouseholdState(n.family_uid, "t", [n.uid])
    family_links.parent_link(sim.state.npcs, elder, spouse)
    family_links.parent_link(sim.state.npcs, person, child)
    family_links.marry(sim.state, spouse, person, 0)
    elder.wealth = 100
    spouse.wealth = child.wealth = 0
    sim.state.households[person.family_uid].hardship_score = 70
    return sim


class DynastyTests(unittest.TestCase):
    def test_existing_marriage_adds_missing_ties_without_repairing_feuds(self):
        sim = fixture((69, 44, 42))
        elder, child, partner = sim.actors
        family_links.parent_link(sim.state.npcs, elder, child)
        child.spouse_uid, partner.spouse_uid = partner.uid, child.uid
        partner.relationships[elder.uid] = {"trust": -9, "fear": 33}
        sim.family.ensure_settlement_identity("t")
        self.assertEqual(partner.kinship[elder.uid], "parent_in_law")
        self.assertEqual(partner.relationships[elder.uid], {"trust": -9, "fear": 33})
        before = sim.state.to_dict()
        sim.family.ensure_settlement_identity("t")
        self.assertEqual(before, sim.state.to_dict())

    def test_in_laws_can_help_once_per_boundary_without_combining_households(self):
        sim = assistance()
        state = sim.state
        elder, spouse, person, child = sim.actors
        self.assertEqual(person.kinship[elder.uid], "parent_in_law")
        self.assertEqual(spouse.kinship[child.uid], "stepchild")
        self.assertTrue(family_links.related(spouse, child, {}))
        self.assertNotIn(spouse.uid, child.parents)
        before = sum(n.wealth for n in sim.actors)
        kin_support.help_relatives(state, {"t": sim.actors}, SEASON, evaluate)
        self.assertEqual(sum(n.wealth for n in sim.actors), before)
        self.assertEqual(100-elder.wealth, state.households[person.family_uid].total_income)
        self.assertEqual(person.wealth-20, state.households[elder.family_uid].total_spent)
        self.assertGreater(person.wealth, 20)
        self.assertEqual(person.memories[-1]["type"], "kin_support")
        snapshot = state.to_dict()
        kin_support.help_relatives(state, {"t": sim.actors[::-1]}, SEASON, evaluate)
        self.assertEqual(snapshot, state.to_dict())
        elder.migration_uid = "moving"
        frozen = state.to_dict()
        kin_support.help_relatives(state, {"t": sim.actors}, SEASON * 2, evaluate)
        self.assertEqual(frozen, state.to_dict())

    def test_succession_follows_living_local_branch_then_collateral(self):
        sim = fixture((86, 60, 25, 41, 38))
        old, dead, heir, cousin, rich = sim.actors
        old.alive = dead.alive = False
        rich.wealth = 5000
        family_links.parent_link(sim.state.npcs, old, dead)
        family_links.parent_link(sim.state.npcs, dead, heir)
        sim.state.dynasties["d"] = DynastyState("d", "House Vale", "", old.uid, [old.uid, cousin.uid])
        gov = GovernanceSystem(sim.state, b"kin", sim.family.history)
        self.assertIs(gov._choose_candidate("", "hereditary", old.uid), heir)
        office = OfficeState("seat", "", "Keeper", heir.uid, "hereditary", SEASON, [old.uid])
        gov._ensure_dynasty(office, heir.uid)
        self.assertIn(heir.uid, sim.state.dynasties["d"].members)
        self.assertEqual(len(sim.state.dynasties), 1)
        heir.faction_id = "away"
        self.assertIs(gov._choose_candidate("", "hereditary", old.uid), cousin)
        self.assertIs(gov._choose_candidate("", "merit", old.uid), rich)
        sim.family._child(sim.town, cousin, rich, SEASON)
        self.assertIn(cousin.children[0], sim.state.dynasties["d"].members)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_native_pledges_match_purses_memories_and_all_thresholds(self):
        sim, expected = assistance(), assistance()
        kin_support.help_relatives(expected.state, {"t": expected.actors}, SEASON, evaluate)
        rows = []
        for fear in (0, 34, 35):
            for trust in (-1, 0, 9, 10, 100):
                for surplus in (0, 3, 4, 48, 1000000):
                    for stress in (0, 29, 30):
                        rows.extend((surplus, stress, trust, 9, fear, 100))
        with terrain_worker() as client, kinship_batches(sim, client, verify=True) as stats:
            sim.family._decide(SUPPORT, rows)
            kin_support.help_relatives(sim.state, {"t": sim.actors}, SEASON, sim.family._decide)
        self.assertEqual(expected.state.to_dict(), sim.state.to_dict())
        self.assertEqual((stats["verified"], stats["support"], stats["errors"], stats["fallback"]), (2, 2, 0, 0))


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.sim, self.elder, self.npc, _ = training_ground(self)
        self.state = self.sim.state
        self.town = self.state.settlements["t"] = SettlementState("t", "Vale", 0, 0, 9, 9, 30, "", "", "")
        self.state.discovered_settlements = ["t"]
        self.elder.settlement_id = self.npc.settlement_id = "t"
        self.npc.occupation = "farmer"
        self.ctx = SimpleNamespace(sim=self.sim, player_id=1, entities=self.sim.entities, registry=self.sim.registry)
        self.pack = self.sim.entities.get(1, Inventory)
        self.pack.add(COIN, 500)
        self.fields = [LandUseParcel(f"parcel:{i}", "plan", [(9 + i, 9)], "farm", fertility=72,
                                     purpose="field") for i in range(2)]
        self.plan = SimpleNamespace(parcels=self.fields)
        self.sim.settlement_physicalization.skeleton_for = lambda sid: self.plan
        self.sim.settlement_physicalization.field_at = lambda pos: self.fields[0]
        self.sim.settlement_physicalization.cell_at = lambda pos: SimpleNamespace(settlement_id="t", road_ids=())

    def ask(self, topic, item="", price=0):
        return self.sim.execute(ConverseCommand(1, self.npc.uid, topic, item, price)).chat_reply

    def test_answers_reveal_only_the_asked_branch_and_never_introduce_relatives(self):
        family_links.parent_link(self.state.npcs, self.elder, self.npc)
        self.state.introduced_npcs.remove(self.elder.uid)
        self.state.discovered_npcs.remove(self.elder.uid)
        before = deepcopy(self.state.to_dict())
        options = chat_threads.links(self.sim, self.npc, "family")
        self.assertNotIn(self.elder.name, str(options))
        self.assertNotIn("ask:kin_parents", dict(options))
        self.assertEqual(before, self.state.to_dict())
        self.assertNotIn(self.elder.name, self.ask("kin_parents"))
        self.npc.relationships["player"] = {"trust": 15}
        self.assertNotIn(self.elder.name, self.ask("kin_person", self.elder.uid))
        self.assertNotIn(self.elder.name, self.ask("kin_children"))
        self.assertIn(self.elder.name, self.ask("kin_parents"))
        self.assertIn(self.elder.name, self.ask("kin_person", self.elder.uid))
        self.assertIn(self.elder.uid, self.state.discovered_npcs)
        self.assertNotIn(self.elder.uid, self.state.introduced_npcs)
        self.npc.relationships["player"]["fear"] = 40
        self.assertNotIn(self.elder.name, self.ask("kin_person", self.elder.uid))

    def test_every_authored_topic_connected_and_every_standard_question_answerable(self):
        tree = load_dialogue_tree()
        self.assertTrue({key for _, targets in chat_threads.BRIDGES.values() for key in targets}.issubset(tree.nodes))
        self.assertFalse((set(conversation.LOCAL) | set(conversation.PERSONAL)) - chat_threads.BRIDGES.keys())
        self.npc.relationships["player"] = {"trust": 45}
        for key in conversation.QUESTIONS:
            with self.subTest(key=key):
                self.assertNotIn("I don’t understand", self.ask(key))
                for token, label in chat_threads.links(self.sim, self.npc, key):
                    self.assertTrue(label)
                    if token.startswith("ask:"):
                        self.assertIn(token[4:], conversation.QUESTIONS)
        self.assertIn("Common field", self.ask("surroundings"))
        self.assertIn("until", self.ask("shift"))
        self.town.food_stress = 80
        self.assertIn("Famine", self.ask("guild"))

    def test_live_authored_walk_covers_the_catalog_across_four_professions(self):
        self.npc.relationships["player"] = {"trust": 50}
        reached = set()
        for trade in ("farmer", "smith", "guard", "healer"):
            self.npc.occupation = trade
            before = deepcopy(self.state.to_dict())
            root = RouteState("personal", "Chat")
            todo = [(key, line, root) for subject in chat_threads.BRIDGES
                    for key, line in chat_threads.links(self.sim, self.npc, subject)]
            seen = set()
            while todo:
                key, line, parent = todo.pop()
                if not key.startswith("story:") or key in seen:
                    continue
                seen.add(key)
                branch = chat_threads.follow(self.sim, self.npc, key, line, parent)
                self.assertTrue(branch.payload["reply"])
                reached.add(key[6:])
                todo.extend((k, title, branch) for k, title in branch.payload["links"])
            self.assertEqual(before, self.state.to_dict())
        self.assertEqual(set(load_dialogue_tree().nodes), reached)

    def test_real_widget_branch_backtracks_through_named_family_and_authored_roads(self):
        self.npc.relationships["player"] = {"trust": 50}
        family_links.parent_link(self.state.npcs, self.elder, self.npc)
        def pick(key):
            return lambda frame: "UI_SELECT:" + str(frame["rows"].index(key))
        term = RecordingDialogueTerm([
            pick("personal"), pick("family"), pick("follow"), pick("relative:" + self.elder.uid),
            "ESC", "ESC", "ESC", pick("local"), pick("roads"), pick("follow"), pick("story:area.roads"),
            pick("story:area.roads.crossings"), "ESC", "ESC", "ESC", "ESC", "ESC",
        ], capacity=20)
        chat.speak(self.ctx, term, self.npc)
        self.assertIn(self.elder.name, term.frames[4]["data"]["opening"])
        for child, restored in ((3, 5), (2, 6), (11, 13), (10, 14)):
            self.assertEqual(term.frames[child]["data"]["opening"], term.frames[restored]["data"]["opening"])
        self.assertEqual(term.frames[5]["rows"][term.frames[5]["selected"]], "relative:" + self.elder.uid)
        self.assertEqual(term.frames[13]["rows"][term.frames[13]["selected"]], "story:area.roads.crossings")

    def test_undiscovered_place_and_backstory_stay_private_and_language_cannot_be_bypassed(self):
        self.npc.relationships["player"] = {"trust": 50}
        self.state.discovered_settlements.clear()
        self.town.crop_ids = ["core:wheat"]
        self.npc.backstory.update(upbringing="Secret Guild of Vale", formative_event="Secret person")
        self.assertNotIn("Secret", self.ask("kin_roots"))
        for topic in ("market_news", "plants", "guild"):
            self.assertNotIn(self.town.name, self.ask(topic))
        self.assertFalse(land_titles.offers(self.sim, self.npc))
        family_links.parent_link(self.state.npcs, self.elder, self.npc)
        self.npc.language_fluency[language.CODES[0]] = 100
        self.state.player_languages[language.CODES[0]] = 40
        self.assertFalse(chat_threads.links(self.sim, self.npc, "family"))
        self.assertNotIn(self.elder.name, self.ask("kin_parents"))

    def test_navigate_follow_up_and_confirm_or_cancel_title(self):
        def play(keys):
            pending = iter(keys)
            snapshots = []
            def menu(term, nav, rows, **kwargs):
                choice = next(pending)
                route = nav.current
                snapshots.append((route.route_id, route.selected, route.scroll, route.payload["reply"]))
                if choice == "ESC":
                    return "__BACK__" if nav.back() else None
                self.assertIn(choice, dict(rows))
                route.selected = [key for key, label in rows].index(choice)
                return choice
            with patch.object(app, "_stack_menu", side_effect=menu):
                chat.speak(self.ctx, object(), self.npc)
            self.assertEqual(list(pending), [])
            return snapshots
        frames = play(["personal", "work", "follow", "ask:shift", "ESC", "ESC", "ESC", "ESC"])
        self.assertEqual(frames[3], frames[5])
        self.assertEqual(frames[2][3], frames[6][3])
        self.assertIn("until", frames[4][3])
        before = deepcopy(self.state.to_dict())
        play(["trade", "deeds", "deed:0", "ESC", "ESC", "ESC", "ESC"])
        self.assertEqual(before, self.state.to_dict())
        play(["trade", "deeds", "deed:0", "confirm", "ESC", "ESC"])
        self.assertEqual(self.town.property_owners["parcel:0"], "player")

    def test_common_sale_checks_reservations_stale_price_and_reload(self):
        offer = land_titles.offers(self.sim, self.npc)[0]
        total = self.pack.count(COIN) + self.town.wealth
        self.assertIn("changed", self.ask(offer.action, offer.token, offer.price-1))
        self.state.activity_reservations["r"] = SimpleNamespace(settlement_id="t", x=9, y=9, z=0, status="active")
        self.assertIn("changed", self.ask(offer.action, offer.token, offer.price))
        self.state.activity_reservations.clear()
        self.assertIn("yours", self.ask(offer.action, offer.token, offer.price))
        self.assertIn("changed", self.ask(offer.action, offer.token, offer.price))
        self.assertEqual(total, self.pack.count(COIN) + self.town.wealth)
        restored = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(restored.settlements["t"].property_owners[offer.parcel], "player")
        self.assertTrue(land_titles.player_work_allowed(self.sim, self.sim.player_pos))
        self.assertFalse(land_titles.deed_summary(self.sim, self.town))
        self.state.visited_settlements.append(self.town.uid)
        before = deepcopy(self.state.to_dict())
        self.assertIn("Field near 9, 9", str(land_titles.deed_summary(self.sim, self.town)))
        self.assertEqual(before, self.state.to_dict())
        sell, = land_titles.offers(self.sim, self.npc)
        self.assertLess(sell.price, offer.price)
        self.assertIn("common", self.ask(sell.action, sell.token, sell.price))
        self.assertEqual(total, self.pack.count(COIN) + self.town.wealth)

    def test_farmer_buys_living_crops_pay_rent_and_deed_passes_once(self):
        self.npc.wealth = 150
        family_links.parent_link(self.state.npcs, self.elder, self.npc)
        before = self.npc.wealth + self.town.wealth
        sale, rent = land_titles.field_accounts(self.state, self.town, self.plan, [self.npc], SEASON)
        self.assertGreater(sale, 0)
        self.assertEqual(rent, 0)
        self.assertFalse(land_titles.player_work_allowed(self.sim, self.sim.player_pos))
        self.state.crops[pos_key(9, 9, 0)] = CropPlot("core:wheat", 9, 9, 0, 0)
        self.assertEqual(land_titles.field_accounts(self.state, self.town, self.plan, [self.npc], SEASON*2), (0, 1))
        self.assertEqual(self.npc.wealth + self.town.wealth, before)
        self.npc.alive = False
        estates = EstateLedger(self.state, self.sim.family.history)
        estates.settle(self.npc, SEASON*3)
        self.assertEqual(self.town.property_owners["parcel:0"], self.elder.uid)
        saved = self.state.to_dict()
        estates.settle(self.npc, SEASON*4)
        self.assertEqual(saved, self.state.to_dict())
