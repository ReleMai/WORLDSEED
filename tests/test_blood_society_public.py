"""Check actual event, law and conversation writers against the Python rules."""
from array import array
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from tests.test_blood_society import _session
from tools.blood_terrain.society import society_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems import social_actions
from worldseed.systems.dialogue import DialogueOption, DialogueSystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.law import LawSystem
from worldseed.systems.state import NPCState, SecurityIncidentState, TheftRecordState


def _town():
    sim = _session()
    sim.history = HistorySystem(sim.state)
    sim.law = LawSystem(sim.state, b"law-test", sim.history)
    sim.clock = SimpleNamespace(minute=1380)
    return sim


def _records(sim):
    for i in range(137):
        sim.history.record("trade" if i % 3 else "rain", "Event " + str(i), 30000000 - 3*i,
                           salience=5 + i % 4 if i < 55 else 60 + i % 6)
    sim.history._compact_if_needed(max_live=95, batch=27)
    sim.history._compact_if_needed(max_live=95, batch=33)
    return sim.history.legends()


class PublicFailureTests(unittest.TestCase):
    def test_truncated_archive_does_not_apply_any_partial_group(self):
        sim, expected = _town(), _town()
        client = Mock()
        client.simulation.return_value = (memoryview(array("i", [39, 22])), 2)
        with society_batches(sim, client) as stats:
            self.assertEqual(_records(sim), _records(expected))
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertEqual((stats["errors"], stats["fallback"], stats["batches"]), (1, 3, 0))
        client.simulation.assert_called_once()


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class PublicNativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())

    def check_stats(self, stats, *stages):
        self.assertEqual((stats["fallback"], stats["errors"]), (0, 0))
        self.assertEqual(stats["verified"], stats["batches"])
        for stage in stages:
            self.assertGreater(stats[stage], 0, stage)

    def test_legal_authority_preserves_fines_wealth_witnesses_and_history_order(self):
        sim, expected = _town(), _town()

        def enforce(session):
            state = session.state
            state.npcs["guard"] = NPCState("guard", "Guard", 28, "guard", [], 0, 0, 0, "t", "f")
            state.settlements["t"].law.update(theft=90, assault=90)
            for i, uid in enumerate(("player", "n", "player")):
                key = str(i)
                state.security_incidents[key] = SecurityIncidentState(
                    key, "t", "shop", uid, "assault", 20-i, 5, witnessed=i < 2)
                state.theft_records[key] = TheftRecordState(
                    key, "t", uid, "owner", "core:iron", 1, 120, 25-i, witnessed=i < 2)
            for day in range(1, 4):
                session.law.daily_update(day * 1440)

        enforce(expected)
        with society_batches(sim, self.client, verify=True) as stats:
            enforce(sim)
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertFalse(sim.state.security_incidents["2"].resolved)
        self.assertEqual(sim.state.npcs["n"].wealth, 0)
        self.assertEqual(sim.state.player_bounties["t"], 153)
        self.check_stats(stats, "watch", "charges")

    def test_dialogue_positive_bucket_negative_floor_and_intimidation(self):
        sim, expected = _town(), _town()

        def choices(session):
            state = session.state
            npc = state.npcs["n"]
            npc.occupation, npc.wealth, npc.hp = "merchant", 58, 40
            npc.relationships["player"] = dict(trust=-2, affection=1, familiarity=3)
            state.introduced_npcs.extend(("n", "missing"))
            system = DialogueSystem(state, b"test")
            self.assertEqual(system.settlement_standing(state, "t"), -1)
            good = DialogueOption("hello", "Hello", "Hi", trust_delta=4, familiarity_delta=1)
            mixed = DialogueOption("ask", "Ask", "Stop", affection_delta=-3, trust_delta=9)
            self.assertTrue(system.apply_option(npc, good, 360))
            self.assertFalse(system.apply_option(npc, good, 361))
            self.assertTrue(system.apply_option(npc, mixed, 362))
            self.assertEqual(npc.relationships["player"]["trust"], 2)
            with patch.object(social_actions, "power", return_value=2):
                return social_actions.pressure(session, npc, npc.relationships["player"])

        baseline = choices(expected)
        with society_batches(sim, self.client, verify=True) as stats:
            self.assertEqual(choices(sim), baseline)
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.check_stats(stats, "standing", "dialogue", "intimidation")

    def test_archive_merges_year_and_type_without_reordering_equal_legends(self):
        sim, expected = _town(), _town()
        baseline = _records(expected)
        with society_batches(sim, self.client, verify=True) as stats:
            legends = _records(sim)
        self.assertEqual(len(legends), 50)
        self.assertEqual(legends, baseline)
        self.assertTrue(all(any(event is kept for kept in sim.state.history) for event in legends))
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertEqual(sum(r["count"] for r in sim.state.history_archive.values()), 55)
        self.check_stats(stats, "archives", "legends")
