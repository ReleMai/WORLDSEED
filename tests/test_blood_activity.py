from array import array
from dataclasses import replace
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.activity import activity_batches
from tools.blood_terrain.worker import DURATION, LIBRARY, MAX_ACTORS, TerrainClient, terrain_worker
from worldseed.core.coords import WorldPos
from worldseed.systems.ai import NPCSystem
from worldseed.systems.lod import LODSystem
from worldseed.systems.state import LivingWorldState, NPCState


def _npc(uid, x, y=0, z=0, *, working=False):
    npc = NPCState(uid, uid, 30, "farmer", [], x, y, z, "", "")
    if working:
        npc.tasks.append({"kind": "perform", "action": "market_shift"})
    return npc


def _simulation(*actors):
    state = LivingWorldState()
    state.npcs.update((actor.uid, actor) for actor in actors)
    ai = NPCSystem(state, b"activity", None, lod=LODSystem(state))
    sim = SimpleNamespace(npcs=ai, state=state, lod=ai.lod)
    # The engine hands these subsystems their bound callbacks during startup.
    for name in ("family", "migration", "disease", "settlement_population"):
        setattr(sim, name, SimpleNamespace(npc_index=ai._index_npc))
    return sim


class _PythonClient:
    def activity(self, near, far, positions):
        rows = iter(positions)
        distances = (max(abs(x), abs(y), abs(z) * 96) for x, y, z in zip(rows, rows, rows))
        return array("i", (1 if d <= near else 2 if d <= far else 0 for d in distances)), 5


class ActivityTests(unittest.TestCase):
    def test_late_indoor_reply_cannot_be_reused_as_npc_tiers(self):
        from multiprocessing import Pipe
        host, child = Pipe()
        self.addCleanup(host.close)
        self.addCleanup(child.close)
        client = TerrainClient(host)
        with patch("tools.blood_terrain.worker.receive", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                client.interior(array("i", [0] * 8), array("i", [1] * 4))
        self.assertTrue(host.closed)
        with self.assertRaises(OSError):
            client.activity(64, 256, array("i", [0] * (361 * 3)))

    def assertActors(self, sim, pos, *actors):
        actual = sim.npcs.tick_managed_npcs(pos)
        self.assertIsInstance(actual, tuple)
        self.assertEqual([id(npc) for npc in actual], [id(npc) for npc in actors])

    def test_stationary_actor_eligibility_changes_without_reusing_old_tasks(self):
        p = WorldPos(0, 0)
        worker, local = _npc("z", 80), _npc("a", -5)
        sim = _simulation(worker, local)
        with activity_batches(sim, _PythonClient(), verify=True) as stats:
            self.assertActors(sim, p, local)
            worker.tasks.append({"kind": "move", "interior_home_door_uid": "door", "x": 80, "y": 0})
            self.assertActors(sim, p, worker, local)
            worker.tasks[0]["x"] = 81
            self.assertActors(sim, p, local)
            worker.tasks[:] = [{"commerce_task": "delivery"}]
            self.assertActors(sim, p, worker, local)
            self.assertEqual(stats["batches"], 1)
            sim.state.interior_actors[worker.uid] = object()
            self.assertActors(sim, p, local)
            del sim.state.interior_actors[worker.uid]
            local.alive = False
            self.assertActors(sim, p, worker)
            worker.tasks.clear()
            self.assertActors(sim, p)
            self.assertEqual(stats["verified"], stats["queries"])

    def test_reindex_movement_replacement_migration_and_rebuild(self):
        p = WorldPos(1, 0)
        actor, other = _npc("z", 65), _npc("a", -1)
        sim = _simulation(actor, other)
        ai = sim.npcs
        with activity_batches(sim, _PythonClient(), verify=True):
            self.assertActors(sim, p, actor, other)
            actor.x = 66  # Same bucket, across the immediate radius.
            ai._index_npc(actor)
            self.assertActors(sim, p, other)
            actor.x = -17
            ai._index_npc(actor)
            self.assertActors(sim, p, actor, other)
            replacement = replace(actor)
            sim.state.npcs[actor.uid] = replacement
            self.assertActors(sim, p, other)
            ai._index_npc(replacement)
            self.assertActors(sim, p, replacement, other)
            replacement.migration_uid = "caravan"
            ai._index_npc(replacement)
            self.assertActors(sim, p, other)
            replacement.migration_uid = ""
            sim.state.npcs[actor.uid] = sim.state.npcs.pop(actor.uid)
            ai.rebuild_spatial_index()
            self.assertActors(sim, p, other, replacement)

    def test_prebound_engine_callbacks_invalidate_window_and_are_restored(self):
        p = WorldPos(0, 0)
        sim = _simulation()
        ai = sim.npcs
        original = ai.tick_managed_npcs, ai._index_npc, ai.rebuild_spatial_index
        services = (sim.family, sim.migration, sim.disease, sim.settlement_population)
        with activity_batches(sim, _PythonClient(), verify=True) as stats:
            self.assertActors(sim, p)
            for i, service in enumerate(services):
                actor = _npc(str(i), 16 * i)
                sim.state.npcs[actor.uid] = actor
                service.npc_index(actor)
                self.assertActors(sim, p, actor)
                actor.x = 500
                service.npc_index(actor)
                self.assertActors(sim, p)
        self.assertEqual(original, (ai.tick_managed_npcs, ai._index_npc, ai.rebuild_spatial_index))
        for service in services:
            self.assertEqual(service.npc_index, original[1])
        calls = stats["queries"]
        actor.x = 0
        ai._index_npc(actor)
        self.assertActors(sim, p, actor)
        self.assertEqual(stats["queries"], calls)

    def test_level_change_before_reindex_and_callback_after_shutdown(self):
        worker = _npc("miner", 1, working=True)
        sim = _simulation(worker)
        client = Mock(wraps=_PythonClient())
        custom = sim.family.npc_index = Mock()
        p = WorldPos(0, 0)
        with activity_batches(sim, client, verify=True):
            borrowed = sim.npcs.tick_managed_npcs
            self.assertIs(sim.family.npc_index, custom)
            self.assertActors(sim, p, worker)
            worker.z = -1
            # The original rectangle query skips a stale level entry.
            self.assertActors(sim, p)
            sim.npcs._index_npc(worker)
            self.assertActors(sim, p, worker)
        client.activity.side_effect = AssertionError("worker already closed")
        worker.x = 5
        self.assertIs(borrowed(p)[0], worker)
        self.assertIs(sim.family.npc_index, custom)

    def test_invalid_requests_and_bad_replies_revert_to_python(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for positions in (array("i"), array("i", [0, 1]), array("q", [0, 0, 0]),
                          array("i", [0]) * (3 * MAX_ACTORS + 3)):
            with self.assertRaises(ValueError):
                client.activity(64, 256, positions)
        pipe.send_bytes.assert_not_called()
        pipe.poll.return_value = True
        actor = _npc("local", 1)
        sim = _simulation(actor)
        for reply in (b"", array("i", [-1]).tobytes(), array("i", [3]).tobytes()):
            pipe.reset_mock()
            pipe.recv_bytes.return_value = DURATION.pack(4) + reply
            with activity_batches(sim, client) as stats:
                self.assertActors(sim, WorldPos(0, 0), actor)
                self.assertActors(sim, WorldPos(1, 1), actor)
                self.assertEqual(stats["errors"], 1)
            pipe.send_bytes.assert_called_once()
            with self.assertRaises(ValueError), activity_batches(sim, client, verify=True):
                sim.npcs.tick_managed_npcs(WorldPos(0, 0))

    def test_unknown_lod_and_overfull_window_use_python(self):
        actors = _npc("b", -1), _npc("a", 1)
        sim = _simulation(*actors)
        client = Mock()
        with patch("tools.blood_terrain.activity.MAX_ACTORS", 1), activity_batches(sim, client) as stats:
            self.assertActors(sim, WorldPos(0, 0), *actors)
            sim.npcs.lod = None
            self.assertActors(sim, WorldPos(0, 0), *actors)
            self.assertEqual(stats["fallback"], 2)
        client.activity.assert_not_called()

    def _check_edges(self, client):
        far = _npc("z", 256, -256, working=True)
        local = _npc("a", -64, 64)
        below = _npc("d", 3, 0, -2, working=True)
        above = _npc("b", 4, 0, 1)
        edge = _npc("c", 257, working=True)
        sim = _simulation(far, local, below, above, edge)
        with activity_batches(sim, client, verify=True) as stats:
            self.assertActors(sim, WorldPos(0, 0), far, local, below)
            self.assertActors(sim, WorldPos(1, 0), far, below, edge)
            self.assertActors(sim, WorldPos(0, 0, 1), far, above)
            below.z = 1
            sim.npcs._index_npc(below)
            self.assertActors(sim, WorldPos(0, 0, 1), far, below, above)
            below.z = 4
            sim.npcs._index_npc(below)
            self.assertActors(sim, WorldPos(0, 0, 1), far, above)
            self.assertEqual(stats["verified"], 5)
            self.assertGreater(stats["batches"], 0)
            self.assertEqual(stats["fallback"], 0)

    def test_relative_tier_edges_and_z_changes(self):
        self._check_edges(_PythonClient())

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_edge_tiers_preserve_live_identity_and_order(self):
        with terrain_worker() as client:
            self._check_edges(client)
