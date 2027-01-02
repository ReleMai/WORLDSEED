from array import array
from copy import deepcopy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.decisions import decision_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems.ai import NPCSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.npc_schedule import daily_schedule
from worldseed.systems.state import LivingWorldState, NPCState


def _fixture():
    state = LivingWorldState()
    state.factions["f"] = SimpleNamespace(at_war=True)
    economy = EconomySystem.__new__(EconomySystem)
    economy.targets = {"grain": 20}
    sim = SimpleNamespace(npcs=NPCSystem(state, b"decisions", None), economy=economy)
    npc = NPCState("z", "Worker", 22, "farmer", [], 0, 0, 0, "town", "f", workplace_id="field")
    town = SimpleNamespace(uid="town", food_stress=80, stocks={"grain": 22}, knowledge=[])
    return sim, npc, town


def _reply(*words):
    return memoryview(array("i", words)), 7


class DecisionTests(unittest.TestCase):
    def test_goal_commit_scoped_and_verified_before_writing(self):
        sim, npc, town = _fixture()
        npc.thirst, npc.hunger = 75, 80
        npc.tasks.append({"kind": "move", "x": 5})
        expected = deepcopy(npc)
        expected.goal, expected.goal_score = "drink", 400
        client = Mock()
        client.simulation.side_effect = [_reply(0, 400), _reply(1, 330)]
        with decision_batches(sim, client, verify=True) as stats:
            self.assertEqual(sim.npcs.select_utility_goal(npc, town, 480), ("drink", 400))
            with self.assertRaisesRegex(AssertionError, "utility mismatch"):
                sim.npcs.select_utility_goal(npc, town, 480)
            self.assertEqual(npc, expected)
            self.assertEqual(stats["verified"], 1)
        self.assertNotIn("select_utility_goal", vars(sim.npcs))
        self.assertNotIn("_best_work_offer", vars(sim.economy))

    def _check_work(self, client):
        sim, npc, town = _fixture()
        second = deepcopy(npc)
        second.uid = "a"
        probes = []

        def priority(worker, site, process, stores, minute):
            probes.append((worker.uid, process.id, minute))
            return 1 if process.id == "plant" else 2

        sim.economy.physical_labor_authorities = [SimpleNamespace(local_work_priority=priority)]
        processes = [SimpleNamespace(id=pid, occupation="farmer", priority_good="grain", workers=count,
                                     knowledge=knowledge) for pid, count, knowledge in
                     (("plant", 1, ""), ("skip", 3, ""), ("weed", 1, ""), ("harvest", 1, ""), ("x", 1, "locked"))]
        context = {"farmer": [npc, second]}, {}
        with decision_batches(sim, client, verify=True) as stats:
            result = sim.economy._local_assignment(town, 2, processes, context, 2)
            self.assertEqual(result, ("harvest", "a"))
            self.assertEqual(probes, [(worker, job, 2880) for worker in ("z", "a")
                                      for job in ("plant", "weed", "harvest")])
            self.assertEqual(stats["offers"], 6)
            self.assertEqual(stats["verified"], 1)

    def test_tending_beats_planting_at_saturated_market(self):
        client = Mock()
        client.simulation.return_value = _reply(5, 2)
        self._check_work(client)
        name, params, rows, words = client.simulation.call_args.args
        self.assertEqual((name, list(params), words), ("ws_decisions_v1", [1], 2))
        self.assertEqual(list(rows[-4:]), [2, -2, 0, 0])

    def test_overflow_and_failed_worker_do_not_replay_physical_checks(self):
        sim, npc, town = _fixture()
        client = Mock()
        client.simulation.return_value = _reply(90)
        with decision_batches(sim, client) as stats:
            rank = sim.economy._best_work_offer
            self.assertEqual(rank(((2, n, "p", str(n)) for n in range(4098))), ("p", "4097"))
            self.assertEqual(rank([(2**32, 3, "job", "b")]), ("job", "b"))
            client.simulation.assert_not_called()
            self.assertEqual(rank(iter([(1, 5, "job", "a")])), ("job", "a"))
            npc.rest = 100
            self.assertEqual(sim.npcs.select_utility_goal(npc, town, 470), ("rest", 280))
            self.assertEqual(client.simulation.call_count, 1)
            self.assertEqual((stats["fallback"], stats["errors"]), (4, 1))

    def test_invalid_or_blocked_native_goal_falls_back_to_python(self):
        for reply in (_reply(-1, 0), _reply(0, 400), _reply(1, 2**30)):
            sim, npc, town = _fixture()
            npc.thirst, npc.hunger = 75, 80
            npc.memories.append(dict(type="route_blocked", subject="drink", minute=440))
            client = Mock()
            client.simulation.return_value = reply
            with decision_batches(sim, client) as stats:
                self.assertEqual(sim.npcs.select_utility_goal(npc, town, 470), ("eat", 330))
                self.assertEqual((stats["fallback"], stats["errors"]), (1, 1))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_group_rechecks_impressions_before_applying_work_bias(self):
        sim, npc, town = _fixture()
        system = sim.npcs
        system.state.settlements[town.uid] = town
        minute = next(b.start_minute for b in daily_schedule(npc, system.seed) if b.activity == "work")
        npc.hunger = npc.thirst = npc.rest = 0
        npc.relationships["player"] = {"good_until": minute + 1}
        scores = []
        with terrain_worker() as client, decision_batches(sim, client, verify=True) as stats:
            for expire in (False, True):
                for actor in system._indexed_tick_npcs((npc,), minute):
                    if expire:
                        actor.relationships["player"].clear()
                    scores.append(system.select_utility_goal(actor, town, minute))
        self.assertEqual(scores, [("work", 122), ("work", 120)])
        self.assertEqual((stats["grouped_goals"], stats["invalidated"], stats["fallback"]), (1, 1, 0))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_goals_across_schedule_boundaries_and_named_job_ties(self):
        sim, npc, town = _fixture()
        with terrain_worker() as client:
            self._check_work(client)
            with decision_batches(sim, client, verify=True) as stats:
                for occupation, age in (("farmer", 22), ("guard", 32), ("child", 10),
                                        ("scholar", 40), ("priest", 52), ("unemployed", 64)):
                    npc.occupation, npc.age = occupation, age
                    npc.traits = ["ambitious", "kind", "greedy"]
                    npc.needs.update(social=99, faith=62, health=10, learning=48)
                    for block in daily_schedule(npc, sim.npcs.seed):
                        minute = block.start_minute
                        for hunger, thirst, rest, hp in ((0, 0, 0, 100), (79, 74, 79, 51), (85, 75, 80, 50)):
                            npc.hunger, npc.thirst, npc.rest, npc.hp = hunger, thirst, rest, hp
                            npc.wealth = 0
                            npc.memories[:] = [dict(type="route_blocked", subject="eat", minute=minute - 44),
                                               dict(type="water_shortage", subject=town.uid, minute=minute - 89)]
                            sim.npcs.select_utility_goal(npc, town, minute)
                            sim.npcs.select_utility_goal(npc, town, minute + 1)
                self.assertGreater(stats["goals"], 250)
                self.assertEqual(stats["goals"], stats["verified"])
                self.assertEqual(stats["fallback"], 0)
