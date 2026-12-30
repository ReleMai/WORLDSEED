"""Founding, courtship, surviving family edges and succession over a century."""
from collections import Counter
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.kinship import kinship_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import family_links as links
from worldseed.systems.disease import EpidemiologySystem
from worldseed.systems.family import FamilySystem, MAX_LIVING_RESIDENTS, SEASON
from worldseed.systems.family_estates import EstateLedger
from worldseed.systems.family_rules import BIRTH, COURTSHIP, ESTATE, FOUNDERS, evaluate
from worldseed.systems.history import HistorySystem
from worldseed.systems.interior_state import InteriorFurniture, InteriorPlan
from worldseed.systems.names import HUMAN_FIRST
from worldseed.systems.state import (ContainerState, DoorSecurityState, GraveState, HouseholdState,
                                     LivingWorldState, NPCState, PhysicalKeyState, PropertyState, SettlementState)
from worldseed.ui.family_tree import family_rows


def fixture(ages=(), reverse=False):
    state = LivingWorldState()
    town = state.settlements["t"] = SettlementState("t", "Oakshire", 0, 0, 0, 0, 100, "", "", "")
    actors = [NPCState(f"resident:{i}", f"{HUMAN_FIRST[i % len(HUMAN_FIRST)]} Vale", age,
                       "farmer", ["kind", "patient"], 0, 0, 0, town.uid, "") for i, age in enumerate(ages)]
    for person in reversed(actors) if reverse else actors:
        state.npcs[person.uid] = person
    family = FamilySystem(state, b"generations", HistorySystem(state))
    return SimpleNamespace(family=family, state=state, town=town, actors=actors)


def run_century(sim):
    sim.family.ensure_settlement_identity("t")
    for month in range(1, 401):
        sim.state.clock_minute = month * SEASON
        sim.family.monthly_update(sim.state.clock_minute)
    return sim.state.to_dict()


AGES = tuple(18 + i * 47 // 36 for i in range(36))


class FamilyTests(unittest.TestCase):
    def test_founders_stable_ancestors_and_no_spouses_from_same_line(self):
        first, second = fixture(AGES), fixture(AGES, reverse=True)
        for sim in (first, second):
            sim.family.ensure_settlement_identity("t")
        state = first.state
        self.assertEqual(state.to_dict(), second.state.to_dict())
        self.assertGreater(len({a.name.split()[1] for a in first.actors}), 5)
        self.assertTrue(any(a.parents for a in first.actors))
        self.assertTrue(any(a.spouse_uid for a in first.actors))
        for person in first.actors:
            if person.spouse_uid:
                spouse = state.npcs[person.spouse_uid]
                self.assertEqual(spouse.spouse_uid, person.uid)
                self.assertNotEqual(spouse.lineage_uid, person.lineage_uid)
            for parent in person.parents:
                self.assertEqual(person.name.split()[1], state.npcs[parent].name.split()[1])
                self.assertIn(person.uid, state.npcs[parent].children)
        before = state.to_dict()
        first.family.ensure_settlement_identity("t")
        self.assertEqual(before, state.to_dict())

    def test_no_close_kin_union_or_birth_even_on_lucky_roll(self):
        sim = fixture((65, 46, 43, 23, 22))
        grandparent, parent, aunt, first, second = sim.actors
        for source, child in ((grandparent, parent), (grandparent, aunt), (parent, first), (aunt, second)):
            links.parent_link(sim.state.npcs, source, child)
        self.assertEqual(parent.kinship[aunt.uid], "sibling")
        self.assertEqual(grandparent.kinship[first.uid], "grandchild")
        with patch("worldseed.systems.family.hash_u64", return_value=0):
            sim.family.monthly_update(SEASON)
            self.assertFalse(any(a.spouse_uid for a in sim.actors))
            # A legacy couple with an actual shared grandparent cannot add children.
            first.spouse_uid, second.spouse_uid = second.uid, first.uid
            sim.family.monthly_update(SEASON * 2)
        self.assertFalse(first.children)
        self.assertEqual(sim.town.population, 100)

    def test_mutual_courtship_fear_and_bereavement(self):
        sim = fixture((26, 24, 28))
        a, b, c = sim.actors
        c.migration_uid = "caravan"
        with patch("worldseed.systems.family.hash_u64", return_value=12):
            sim.family.monthly_update(SEASON)
        self.assertGreater(a.relationships[b.uid]["affection"], 0)
        self.assertEqual(b.memories[-1]["type"], "courtship")
        b.relationships[a.uid]["fear"] = 90
        with patch("worldseed.systems.family.hash_u64", return_value=0):
            sim.family.monthly_update(2 * SEASON)
            self.assertFalse(a.spouse_uid)
            b.relationships[a.uid]["fear"] = 0
            sim.family.monthly_update(3 * SEASON)
            self.assertEqual(a.spouse_uid, b.uid)
            self.assertFalse(a.children)
            b.alive = False
            EstateLedger(sim.state, sim.family.history).settle(b, 4 * SEASON)
            self.assertEqual(a.kinship[b.uid], "late_spouse")
            self.assertFalse(a.spouse_uid)
            c.migration_uid = ""
            sim.family.monthly_update(6 * SEASON)
        self.assertEqual(a.spouse_uid, c.uid)
        self.assertEqual(a.marriages, {b.uid: 3 * SEASON, c.uid: 6 * SEASON})
        text = str(family_rows(sim.state, a, set(sim.state.npcs)))
        self.assertIn("Late spouse", text)
        self.assertIn("married Y2", text)

    def test_birthday_spacing_hardship_and_housing(self):
        sim = fixture((32, 32))
        a, b = sim.actors
        a.family_uid = "home"
        a.lineage_uid = "lineage:first"
        home = sim.state.households["home"] = HouseholdState("home", "t", [a.uid, b.uid])
        a.home_id = "cottage"
        cottage = sim.state.properties[a.home_id] = PropertyState(a.home_id, "t", "home", b.uid,
                                                                 120, 4, 2, [a.uid])
        links.marry(sim.state, a, b, 0)
        with patch("worldseed.systems.family.hash_u64", return_value=0):
            home.hardship_score = 66
            sim.family.monthly_update(SEASON)
            self.assertFalse(a.children)
            home.hardship_score = 0
            sim.family.monthly_update(2 * SEASON)
            child = sim.state.npcs[a.children[0]]
            self.assertEqual(child.name.split()[1], a.name.split()[1])
            self.assertIn(child.uid, home.member_uids)
            self.assertEqual(child.home_id, cottage.uid)
            self.assertEqual(cottage.occupants, [a.uid, child.uid])
            sim.family.monthly_update(4 * SEASON)
            self.assertEqual(child.age, 0)
            self.assertEqual(len(b.children), 1)
            sim.town.housing_capacity = 3
            sim.family.monthly_update(6 * SEASON)
            self.assertEqual(child.age, 1)
            self.assertEqual(len(b.children), 1)
            sim.town.housing_capacity = 4
            sim.family.monthly_update(7 * SEASON)
            self.assertEqual(len(b.children), 2)
            self.assertEqual(child.kinship[b.children[1]], "sibling")
            self.assertFalse(sim.state.npcs[b.children[1]].home_id)
        self.assertEqual(sim.town.population, 102)

    def test_real_cash_and_existing_titles_pass_once_even_through_a_dead_branch(self):
        sim = fixture((76, 64, 45, 39, 18))
        dead, spouse, adult, late_child, orphan = sim.actors
        state = sim.state
        links.marry(state, dead, spouse, 0)
        for parent, child in ((dead, adult), (dead, late_child), (late_child, orphan)):
            links.parent_link(state.npcs, parent, child)
        late_child.alive = False
        dead.wealth = 11
        for person in (dead, spouse, adult, orphan):
            person.family_uid = person.uid
            state.households[person.uid] = HouseholdState(person.uid, "t", [person.uid])
        before = sum(n.wealth for n in state.npcs.values()) + sim.town.wealth
        adult.home_id = "house"
        prop = state.properties["house"] = PropertyState("house", "t", "home", dead.uid, 100, 4, 3,
                                                       [dead.uid, adult.uid])
        sim.town.property_owners[prop.uid] = dead.uid
        door = state.door_security["door"] = DoorSecurityState("door", "t", "house", 0, 0, owner_uid=dead.uid,
                                                              picked=True, lock_uid="lock:house")
        state.physical_keys["key"] = PhysicalKeyState("key", door.lock_uid, dead.uid)
        state.physical_keys["copy"] = PhysicalKeyState("copy", door.lock_uid, "player")
        state.physical_keys["foreign"] = PhysicalKeyState("foreign", "lock:other", dead.uid)
        room = state.interiors["room"] = InteriorPlan("room", "house", "door", 0, 0, 0, 5000, 5000,
                                                      owner_uid=dead.uid)
        room.furniture.append(InteriorFurniture("table", "core:table", 0, 0, 50, 50, dead.uid))
        store = state.containers["store"] = ContainerState("store", 0, 0, 0, dead.uid, 10, 10,
                                                         {"core:wheat": 2}, kind="property", property_id="house")
        dead.alive = False
        ledger = EstateLedger(state, sim.family.history)
        ledger.settle(dead, SEASON)
        self.assertEqual((dead.wealth, spouse.wealth, adult.wealth, orphan.wealth), (0, 24, 24, 23))
        self.assertEqual(state.households[dead.uid].total_spent, 11)
        self.assertEqual(state.households[orphan.uid].total_income, 3)
        self.assertEqual(before, sum(n.wealth for n in state.npcs.values()) + sim.town.wealth)
        self.assertEqual(prop.occupants, [adult.uid])
        self.assertTrue(door.picked)
        self.assertEqual(room.owner_uid, adult.uid)
        self.assertEqual(room.furniture[0].owner_uid, adult.uid)
        self.assertEqual(state.physical_keys["key"].owner_uid, adult.uid)
        self.assertEqual(state.physical_keys["copy"].owner_uid, "player")
        self.assertEqual(state.physical_keys["foreign"].owner_uid, dead.uid)
        self.assertEqual(store.items, {"core:wheat": 2})
        self.assertEqual({sim.town.property_owners["house"], prop.owner_uid, door.owner_uid, store.owner}, {adult.uid})
        snapshot = state.to_dict()
        restored = LivingWorldState.from_dict(snapshot)
        EstateLedger(restored, HistorySystem(restored)).settle(restored.npcs[dead.uid], SEASON * 2)
        self.assertEqual(snapshot, restored.to_dict())
        adult.alive = False
        ledger.settle(adult, SEASON)
        self.assertEqual(prop.owner_uid, sim.town.uid)
        self.assertEqual(before, sum(n.wealth for n in state.npcs.values()) + sim.town.wealth)

    def test_body_loot_first_then_only_the_unclaimed_purse_is_inherited(self):
        sim = fixture((51, 24))
        dead, child = sim.actors
        links.parent_link(sim.state.npcs, dead, child)
        dead.alive = False
        gid = "grave:" + dead.uid
        sim.state.graves[gid] = GraveState(gid, dead.uid, dead.name, 0, 0, 0, SEASON - 1, "body")
        sim.family.monthly_update(SEASON)
        self.assertEqual(dead.wealth, 20)
        dead.wealth -= 7
        sim.family.monthly_update(2 * SEASON)
        self.assertEqual((dead.wealth, child.wealth), (0, 33))

    def test_same_boundary_estates_ignore_dictionary_insertion_order(self):
        def run(sim):
            elder, parent, child = sim.actors
            links.parent_link(sim.state.npcs, elder, parent)
            links.parent_link(sim.state.npcs, parent, child)
            with patch("worldseed.systems.family.hash_u64", return_value=0):
                sim.family._mortality(SEASON)
            self.assertEqual(child.wealth, 60)
            return sim.state.to_dict()
        self.assertEqual(run(fixture((95, 70, 48))), run(fixture((95, 70, 48), reverse=True)))

    def test_legacy_names_preserved_and_invalid_dates_rejected(self):
        sim = fixture((54, 26))
        raw = sim.state.to_dict()
        for row in raw["npcs"].values():
            for key in ("birth_minute", "marriages", "estate_minute"):
                row.pop(key)
        state = LivingWorldState.from_dict(raw)
        state.discovered_npcs = list(state.npcs)
        family = FamilySystem(state, b"generations", HistorySystem(state))
        family.ensure_settlement_identity("t")
        self.assertEqual([n.name for n in state.npcs.values()], [p.name for p in sim.actors])
        self.assertFalse(validate_sim_state(state.to_dict()))
        row = raw["npcs"]["resident:0"]
        row.update(birth_minute=-20, marriages={"ghost": 0})
        self.assertIn("invalid NPC family dates: resident:0", validate_sim_state(raw))
        self.assertIn("invalid NPC marriages: resident:0", validate_sim_state(raw))

    def test_a_century_retains_generations_after_history_compaction(self):
        sim = fixture(AGES)
        raw = run_century(sim)
        self.assertEqual([], validate_sim_state(raw))
        state = LivingWorldState.from_dict(raw)
        self.assertEqual(raw, state.to_dict())
        self.assertLessEqual(sum(n.alive for n in state.npcs.values()), MAX_LIVING_RESIDENTS)
        self.assertEqual(state.settlements["t"].wealth + sum(n.wealth for n in state.npcs.values()), 500 + len(AGES) * 20)
        events = Counter(e.event_type for e in state.history)
        for kind in ("birth", "death", "marriage", "inheritance"):
            self.assertGreater(events[kind], 0)
        self.assertEqual(state.settlements["t"].population, 100 + events["birth"] - events["death"])
        state.history.clear()
        known = set(state.npcs)
        self.assertTrue(any("Great-grandparent" in dict(family_rows(state, p, known))
                            for p in state.npcs.values() if p.birth_minute >= 0))
        for n in state.npcs.values():
            for uid in n.parents:
                self.assertIn(n.uid, state.npcs[uid].children)
            if n.spouse_uid:
                self.assertEqual(state.npcs[n.spouse_uid].spouse_uid, n.uid)

    def test_adapter_recovers_before_payout_and_verify_detects_difference(self):
        sim = fixture((44, 34, 25))
        client = Mock()
        client.simulation.return_value = ([0, 0, 1], 5)
        with kinship_batches(sim, client) as stats:
            self.assertEqual(sim.family._decide(ESTATE, range(3), 10), (4, 3, 3))
            self.assertEqual(sim.family._decide(ESTATE, range(2), 11), (6, 5))
        self.assertEqual(stats["errors"], 1)
        self.assertEqual(stats["fallback"], 2)
        self.assertIs(sim.family._decide, evaluate)
        client.simulation.return_value = ([3, 3, 4], 5)
        with kinship_batches(sim, client, verify=True):
            with self.assertRaises(AssertionError):
                sim.family._decide(ESTATE, range(3), 10)


class FamilyUITests(unittest.TestCase):
    def test_all_edges_survive_paging_discovery_and_escape(self):
        from worldseed.app import _npc_profile_menu
        sim = fixture(range(19, 91, 6))
        actors = sim.actors
        for i in range(1, len(actors)):
            links.parent_link(sim.state.npcs, actors[i], actors[i - 1])
        root = actors[0]
        known = {root.uid, actors[1].uid}
        masked = str(family_rows(sim.state, root, known))
        self.assertNotIn(actors[2].name, masked)
        self.assertNotIn(actors[2].uid, masked)
        known.update(sim.state.npcs)
        sim.known_npc_ids = lambda: known
        sim.known_settlement_ids = lambda: {"t"}
        sim.state.introduced_npcs = [root.uid]
        sim.state.discovered_npcs = list(known)
        before = sim.state.to_dict()
        rows = family_rows(sim.state, root, known)
        self.assertEqual(len(rows), len(actors) - 1)
        self.assertIn("Great-grandparent", dict(rows))
        self.assertIn(actors[-1].name, str(rows))

        class Terminal:
            mouse_ui = False

            def __init__(self):
                self.keys = iter(("4", "PGDN", "END", "ESC", "ESC"))
                self.frames = []

            def size(self):
                return 54, 13

            def present(self, frame):
                self.frames.append(frame)

            def read_key(self):
                return next(self.keys)

        term = Terminal()
        _npc_profile_menu(SimpleNamespace(sim=sim), term, root.uid)
        self.assertIn("Parent", term.frames[1])
        self.assertIn(actors[-1].name, term.frames[-2])
        self.assertIn("> 4. Family", term.frames[-1])
        for frame in term.frames:
            self.assertLessEqual(max(map(len, frame.splitlines())), 54)
            self.assertLessEqual(len(frame.splitlines()), 13)
        self.assertEqual(before, sim.state.to_dict())


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class FamilyNativeTests(unittest.TestCase):
    def test_disease_estate_uses_same_blood_and_python_shares(self):
        sim = fixture((58, 21, 22))
        dead, first, second = sim.actors
        dead.wealth = 7
        for child in (first, second):
            links.parent_link(sim.state.npcs, dead, child)
        sim.disease = EpidemiologySystem(sim.state, SimpleNamespace(), b"kin", sim.family.history)
        with terrain_worker() as client, kinship_batches(sim, client, verify=True) as stats:
            sim.disease._death_npc(dead, sim.town, SimpleNamespace(name="fever"), SEASON)
        self.assertEqual((dead.wealth, first.wealth, second.wealth), (0, 24, 23))
        self.assertEqual(stats["estate"], 1)
        self.assertEqual(stats["verified"], 1)
        self.assertIs(sim.disease._estate_decide, evaluate)

    def test_full_state_parity_across_a_century(self):
        sim = fixture(AGES)
        expected = run_century(fixture(AGES))
        with terrain_worker() as client, kinship_batches(sim, client, verify=True) as stats:
            actual = run_century(sim)
        self.assertEqual(expected, actual)
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(stats["errors"] + stats["fallback"], 0)
        for key in ("founders", "courtship", "birth", "estate"):
            self.assertGreater(stats[key], 0)

    def test_pair_boundaries_and_large_estates(self):
        sim = fixture()
        rows = []
        for age in (17, 18, 45, 46, 55, 56, 75, 76):
            for roll in range(100):
                rows.extend((age, age - 1, int(roll == 77), 35, 45, 0, 2, roll, 99, roll % 5, 4, roll))
        with terrain_worker() as client, kinship_batches(sim, client, verify=True) as stats:
            for mode in (FOUNDERS, COURTSHIP, BIRTH):
                sim.family._decide(mode, rows)
            self.assertEqual(sum(sim.family._decide(ESTATE, range(7), 2147483647)), 2147483647)
        self.assertEqual(stats["verified"], 4)
