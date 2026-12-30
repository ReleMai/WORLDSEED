from __future__ import annotations

from array import array
from contextlib import ExitStack
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.preview import PreviewStatus
from tools.blood_terrain.schedule import schedule_batches
from tools.blood_terrain.window import ResidentWindow
from tools.blood_terrain.worker import LIBRARY, TerrainClient, terrain_worker
from worldseed.sim import timing
from worldseed.systems import ai, interiors, npc_schedule
from worldseed.systems.state import NPCState


def _simulation():
    npc = NPCState("worker", "Tess", 28, "farmer", ["kind"], 1, 2, 0, "", "")
    return SimpleNamespace(seed=b"routines", state=SimpleNamespace(npcs={npc.uid: npc})), npc


class SimulationProtocolTests(unittest.TestCase):
    def test_worker_handoff_only_once_and_only_to_the_right_world(self):
        status = PreviewStatus()
        release = Mock()
        owner = ExitStack()
        owner.callback(release)
        sim, client = object(), object()
        status._pending = sim, client, owner
        with ExitStack() as scope:
            self.assertIs(status.take(sim, scope), client)
            self.assertIsNone(status.take(sim, scope))
            status.release()
            release.assert_not_called()
        release.assert_called_once()
        abandoned = ExitStack()
        abandoned.callback(release)
        status._pending = sim, client, abandoned
        with ExitStack() as scope:
            self.assertIsNone(status.take(object(), scope))
            self.assertEqual(release.call_count, 2)

    def test_invalid_buffer_and_name_never_cross_pipe(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        a = array("i", [0])
        for name, p, rows, n in (("unknown", a, a, 1), ("ws_schedule_v1", a, a, 0),
                                 ("ws_schedule_v1", a, a, 240001), ("ws_window_v1", a, a[:0], 1),
                                 ("ws_decisions_v1", array("q", [0]), a, 1),
                                 ("ws_extraction_v1", a * 1025, a, 1)):
            with self.assertRaises(ValueError):
                client.simulation(name, p, rows, n)
        pipe.send_bytes.assert_not_called()

    def test_incomplete_compact_route_retires_pipe(self):
        pipe = Mock()
        pipe.poll.return_value = True
        client = TerrainClient(pipe)
        for bad in (bytes(21), bytes(16) + b"extra", bytes(8) + array("i", (4, 2)).tobytes()):
            pipe.recv_bytes.return_value = bad
            with self.assertRaises(ValueError):
                client.simulation("ws_outdoor_v1", array("i", [0]*5), array("i", [-1]), 5002)
        self.assertEqual(pipe.close.call_count, 3)

    def test_bad_boundary_stream_falls_back_before_any_effect_and_detaches(self):
        sim, npc = _simulation()
        client = Mock()
        client.simulation.return_value = (array("i", (1, 1, 6)), 42)  # hour at 60 missing
        original = ai.schedule_at
        with schedule_batches(sim, client) as stats:
            replay, events = sim._time_boundaries(59, 61, False)
            self.assertTrue(replay)
            self.assertEqual(tuple(events), ((60, True, True), (61, False, True)))
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(ai.schedule_at(npc, sim.seed, 480), original(npc, sim.seed, 480))
            client.simulation.assert_called_once()
        self.assertIs(ai.schedule_at, original)
        self.assertFalse(hasattr(sim, "_time_boundaries"))

    def test_unsupported_horizon_and_other_sim_use_reference(self):
        sim, npc = _simulation()
        client = Mock()
        with schedule_batches(sim, client, verify=True) as stats:
            replay, events = sim._time_boundaries(0, 60 * 24 * 31, False)
            self.assertFalse(replay)
            self.assertEqual(len(tuple(events)), 31 * 24)
            self.assertEqual(ai.schedule_at(npc, b"other", 0), npc_schedule.schedule_at(npc, b"other", 0))
            self.assertEqual(stats["fallback"], 1)
        client.simulation.assert_not_called()


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL unavailable")
class NativeTimelineTests(unittest.TestCase):
    def test_hire_and_release_change_duty_without_changing_trade(self):
        sim, npc = _simulation()
        npc.occupation = "unemployed"
        with terrain_worker() as client, schedule_batches(sim, client, True) as stats:
            for contract, activity in (({}, "leisure"), ({"role": "market"}, "work"), ({}, "leisure")):
                npc.employment = contract
                self.assertEqual(ai.schedule_at(npc, sim.seed, 600).activity, activity)
            self.assertEqual((stats["verified"], stats["fallback"]), (3, 0))

    def test_multiple_tick_rates_and_whole_month_do_not_drift(self):
        sim, _ = _simulation()
        with terrain_worker() as client, schedule_batches(sim, client, True) as stats:
            for step in (1, 7, 15, 61):
                with patch.object(timing, "SIMULATION_TICK_MINUTES", step):
                    for start in (-2, 0, 59, 1439, 2**42):
                        for length in (1, 60, 359, 360, 361, 1440, 43200):
                            for coarse in (False, True):
                                replay, events = sim._time_boundaries(start, start + length, coarse)
                                self.assertEqual(replay, not coarse and length <= 360)
                                if coarse or length > 360:
                                    self.assertTrue(all(h and not tick for _, h, tick in events))
            self.assertEqual(stats["verified"], 280)
            self.assertEqual(stats["fallback"], 0)

    def test_identity_changes_midnight_and_live_leisure(self):
        sim, npc = _simulation()
        with terrain_worker() as client, schedule_batches(sim, client, True) as stats:
            for job, age in (("guard", 41), ("scholar", 13), ("farmer", 59),
                             ("priest", 62), ("retired", 80), ("guard", 22)):
                npc.occupation, npc.age = job, age
                for minute in (-1, 0, 59, 60, 1439, 1440, 1441, *range(0, 1440, 15)):
                    ai.schedule_at(npc, sim.seed, minute)
            minute = next(b.start_minute for b in npc_schedule.daily_schedule(npc, sim.seed)
                          if b.activity == "leisure")
            npc.hp = 100
            first = interiors.schedule_at(npc, sim.seed, minute)
            npc.hp = 45
            self.assertNotEqual(first.label, ai.schedule_at(npc, sim.seed, minute).label)
            self.assertLess(stats["templates"], 8)
            self.assertEqual(stats["verified"], stats["routines"])

    def test_delta_replacement_growth_and_same_worker_reuse(self):
        with terrain_worker() as client:
            first = ResidentWindow(client, True)
            rows = array("i", [64, -12, 0] * 33)
            self.assertEqual(list(first.activity(64, 256, rows)[0]), [1] * 33)
            rows[2], rows[-1] = -1, 3
            tiers, _ = first.activity(64, 256, rows)
            self.assertEqual((tiers[0], tiers[-1]), (2, 0))
            self.assertEqual(first.stats["deltas"], 1)
            self.assertLess(first.stats["sent"], first.stats["baseline"])
            first.activity(64, 256, rows[:3])
            first.activity(64, 256, rows)
            self.assertEqual(first.stats["full"], 3)
            second = ResidentWindow(client, True)
            second.activity(64, 256, array("i", [0, 0, 0] * 33))
            second.activity(64, 256, array("i", [0, 0, 0] * 4096))
            self.assertEqual(second.stats["full"], 2)
