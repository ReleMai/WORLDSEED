from array import array
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

from tools.blood_terrain.outdoor import _decode, _target, outdoor_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.core.coords import WorldPos
from worldseed.systems import ai, walking
from worldseed.systems.building import BuildingSystem
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem
from worldseed.systems.state import LivingWorldState


START = WorldPos(-82, 163)
WALKER = SimpleNamespace(uid="resident")
TABLE = array("i", [10]) * 1024
TABLE[1], TABLE[2], TABLE[4], TABLE[8], TABLE[16], TABLE[32] = 0, 8, 16, 0, 28, 8
TABLE[64], TABLE[128], TABLE[528], TABLE[576], TABLE[640], TABLE[768] = 18, 14, 28, 24, 14, 12


def _fixture():
    state = LivingWorldState()
    actors = ai.NPCSystem(state, b"outdoor", None)
    sim = SimpleNamespace(state=state, npcs=actors)
    calls, costs = [], {}

    def cost(npc, pos, minute, wet):
        calls.append(pos)
        return costs.get(pos, 10)

    actors._walk_cost = cost
    return sim, calls, costs


def _walkers(sim, count):
    actors = tuple(SimpleNamespace(uid=str(i), alive=True, migration_uid="", x=-82, y=110+i*5, z=0,
                    tasks=[dict(kind="move", x=-75, y=110+i*5)]) for i in range(count))
    sim.state.npcs.update((npc.uid, npc) for npc in actors)
    sim.npcs.rebuild_spatial_index()
    return actors


def _straight(*, resumed=False, price=10):
    result = array("i", [0]) * 5002
    result[0], result[1] = 0 if resumed else 4, 2
    if not resumed:
        result[2:6] = array("i", (10 * 8192 + i for i in (3281, 3279, 3361, 3199)))
        result[2] = price * 8192 + 3281
        result[5] |= 1 << 24
    result[4002], result[4003] = 3281, 3280
    return result


class OutdoorAdapterTests(unittest.TestCase):
    def test_broken_group_response_falls_back_before_any_probe(self):
        for reply in (EOFError(), (array("i", [0]) * 516, 3), (array("i", [17]), 3)):
            sim, calls, _ = _fixture()
            actors = _walkers(sim, 2)
            client = Mock()
            client.simulation.side_effect = [(TABLE, 1), reply]
            with outdoor_batches(sim, client) as stats:
                for n, npc in enumerate(sim.npcs._indexed_tick_npcs(actors)):
                    if not n:
                        self.assertFalse(calls)
                    start = WorldPos(npc.x, npc.y)
                    route = sim.npcs._plan_walk(npc, start, start.moved(7, 0), 0, False)
                    self.assertEqual(len(route), 8)
                self.assertEqual((stats["errors"], stats["fallback"]), (1, 2))
            self.assertEqual(client.simulation.call_count, 2)
            self.assertNotIn("_indexed_tick_npcs", vars(sim.npcs))

    def test_incompatible_cost_mapping_disables_native_walks_before_first_probe(self):
        sim, _, _ = _fixture()
        prices = TABLE[:]
        prices[1], prices[2] = prices[2], prices[1]
        client = Mock()
        client.simulation.return_value = prices, 1
        with outdoor_batches(sim, client) as stats:
            goal = START.moved(1, 0)
            self.assertEqual(sim.npcs._plan_walk(WALKER, START, goal, 1, True), [START, goal])
            self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))
        self.assertEqual(client.simulation.call_count, 1)

    def test_changed_cost_never_repeats_a_probe(self):
        sim, calls, costs = _fixture()
        client = Mock()
        client.simulation.side_effect = [(TABLE, 1), (_straight(), 2), (_straight(resumed=True), 2),
                                         (_straight(price=12), 2)]
        goal = START.moved(1, 0)
        original = ai.local_path
        walk = sim.npcs._plan_walk
        costs[goal] = 12
        expected = walk(WALKER, START, goal, 1, True)
        observed = list(calls)
        calls.clear()
        with outdoor_batches(sim, client, verify=True) as stats:
            self.assertEqual(sim.npcs._plan_walk(WALKER, START, goal, 1, True), expected)
            self.assertEqual(calls, observed)
            self.assertEqual(sim.npcs._plan_walk(WALKER, START, goal, 2, True), [START, goal])
            self.assertEqual((stats["verified"], stats["corrected"]), (2, 1))
            self.assertEqual(stats["passes"], 3)
        self.assertIs(ai.local_path, original)
        self.assertEqual(sim.npcs._plan_walk, walk)

    def test_resume_failure_reuses_the_already_observed_prefix(self):
        for reply in (TimeoutError(), (_straight(), 1)):
            sim, calls, costs = _fixture()
            goal = START.moved(1, 0)
            costs[goal] = 28
            expected = sim.npcs._plan_walk(WALKER, START, goal, 1, True)
            observed = list(calls)
            calls.clear()
            client = Mock()
            client.simulation.side_effect = [(TABLE, 1), (_straight(), 1), reply]
            with outdoor_batches(sim, client) as stats:
                self.assertEqual(sim.npcs._plan_walk(WALKER, START, goal, 1, True), expected)
                self.assertEqual(calls, observed)
                self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))
                self.assertEqual(client.simulation.call_args.args[1][5], 4)

    def test_static_layout_revisions_preserve_live_builds_and_actor_keys(self):
        sim, _, _ = _fixture()
        state = sim.state
        registry = SimpleNamespace(structures={"wall": SimpleNamespace(tags=(), passable=False)})
        physical = sim.settlement_physicalization = SettlementPhysicalizationSystem(None, registry, None, None)
        building = sim.building = BuildingSystem(state, registry)
        building.attach_settlement_physicalization(physical)
        keys = SimpleNamespace(actor_has_key=lambda actor, lock: actor == "owner")
        security = sim.property_security = PropertySecuritySystem(state, registry, b"test", physical, None, keys)
        security.authorized_actor = lambda door, uid: False
        physical.door_at = lambda pos: SimpleNamespace(structure_piece_uid="door")
        door = state.door_security["door"] = SimpleNamespace(locked=True, forced=False, lock_uid="lock")
        client = Mock()
        client.simulation.return_value = TABLE, 1
        with outdoor_batches(sim, client, verify=True):
            self.assertTrue(building.passable(START))
            key = walking.pos_key(START.x, START.y, 0)
            state.structures[key] = SimpleNamespace(structure_id="wall")
            self.assertFalse(building.passable(START))
            del state.structures[key]
            self.assertFalse(security.blocks_actor(START, "owner"))
            self.assertTrue(security.blocks_actor(START, "other"))
            door.locked = False
            self.assertFalse(security.blocks_actor(START, "other"))
            physical._boards[START.x, START.y] = "town"
            physical.revision += 1
            self.assertFalse(building.passable(START))
            self.assertTrue(physical.clears_natural_feature(START))

    def test_bad_reply_and_worker_failure_use_python_without_retries(self):
        for reply in (TimeoutError(), (array("i", [0]) * 5002, 1)):
            sim, _, _ = _fixture()
            client = Mock()
            client.simulation.side_effect = [(TABLE, 1), reply]
            with outdoor_batches(sim, client) as stats:
                for z in (1, 0, 0):
                    start = START.moved(0, 0, z)
                    goal = start.moved(1, 0)
                    self.assertEqual(sim.npcs._plan_walk(WALKER, start, goal, 1, True), [start, goal])
                self.assertEqual((stats["errors"], stats["fallback"]), (1, 3))
            self.assertEqual(client.simulation.call_count, 2)

    def test_malformed_trace_indices_and_non_cardinal_paths_are_rejected(self):
        for index, value in ((0, 4001), (1, 1001), (2, 8100), (3, 3281), (4002, 3362), (4003, 1)):
            reply = _straight()
            reply[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                _decode(reply, (41, 40, 0))


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class OutdoorNativeTests(unittest.TestCase):
    def test_pending_walks_preserve_actor_order_live_changes_and_redirects(self):
        sim, calls, costs = _fixture()
        actors = _walkers(sim, 5)
        walk = sim.npcs._plan_walk
        with terrain_worker() as client, outdoor_batches(sim, client, verify=True) as stats:
            for n, actor in enumerate(sim.npcs._indexed_tick_npcs(actors)):
                self.assertIs(actor, actors[n])
                if not n:
                    self.assertFalse(calls)
                start = WorldPos(actor.x, actor.y)
                goal = start.moved(7, 0)
                if n == 1:
                    costs[start.moved(3, 0)] = 0
                if n == 2:
                    goal = goal.moved(1, 0)
                if n == 3:
                    start = start.moved(1, 0)
                if n == 4:
                    continue
                calls.clear()
                expected = walk(actor, start, goal, 0, False)
                reads = list(calls)
                calls.clear()
                self.assertEqual(sim.npcs._plan_walk(actor, start, goal, 0, False), expected)
                self.assertEqual(calls, reads)
            self.assertEqual((stats["groups"], stats["predicted"], stats["grouped"]), (1, 5, 2))
            self.assertEqual((stats["discarded"], stats["corrected"], stats["verified"]), (3, 1, 4))
            self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))

    def test_pending_groups_are_bounded_and_expire_after_each_tick(self):
        sim, _, _ = _fixture()
        actors = _walkers(sim, 26)
        with terrain_worker() as client, outdoor_batches(sim, client, verify=True) as stats:
            self.assertEqual(tuple(sim.npcs._indexed_tick_npcs(actors[:1])), actors[:1])
            self.assertEqual(stats["groups"], 0)
            for actor in sim.npcs._indexed_tick_npcs(actors):
                p = WorldPos(actor.x, actor.y)
                self.assertEqual(len(sim.npcs._plan_walk(actor, p, p.moved(7, 0), 0, False)), 8)
            self.assertEqual((stats["groups"], stats["grouped"], stats["passes"]), (1, 24, 3))
            self.assertEqual((stats["verified"], stats["errors"]), (26, 0))

    def test_real_planner_preserves_exact_checks_and_blocked_goal_radius(self):
        sim, calls, costs = _fixture()
        walk = sim.npcs._plan_walk
        goal = START.moved(8, 0)
        with terrain_worker() as client, outdoor_batches(sim, client, verify=True) as stats:
            for point, value in ((START, 10), (START.moved(3, 0), 0), (goal, 0), (goal, 12)):
                costs[point] = value
                calls.clear()
                expected = walk(WALKER, START, goal, 1, False)
                observed = list(calls)
                calls.clear()
                self.assertEqual(sim.npcs._plan_walk(WALKER, START, goal, 1, False), expected)
                self.assertEqual(calls, observed)
            self.assertEqual(stats["verified"], 4)
            self.assertGreater(stats["corrected"], 0)
            self.assertGreater(stats["passes"], stats["batches"])
            self.assertEqual((stats["fallback"], stats["errors"]), (0, 0))

    def test_player_and_live_locks_never_share_a_cached_permission(self):
        state = LivingWorldState()
        door, goal = START.moved(2, 0), START.moved(4, 0)
        tile = SimpleNamespace(terrain=SimpleNamespace(tags={"soil"}, passable=True))
        reads = []
        world = SimpleNamespace(prepared_tile_at=lambda p: reads.append(p) or tile)
        actors = ai.NPCSystem(state, b"outdoor", None, world=world)
        sim = SimpleNamespace(npcs=actors, state=state)
        actors.property_security = SimpleNamespace(
            blocks_actor=lambda p, uid, minute: p == door and uid == WALKER.uid and minute == 1)
        actors.outdoor_player = lambda: door if minute == 2 else None
        walk = actors._plan_walk
        with terrain_worker() as client, outdoor_batches(sim, client, verify=True) as stats:
            for minute in range(4):
                reads.clear()
                expected = walk(WALKER, START, goal, minute, True)
                original_reads = list(reads)
                reads.clear()
                path = actors._plan_walk(WALKER, START, goal, minute, True)
                self.assertEqual(path, expected)
                self.assertEqual(door in path, minute in (0, 3))
                self.assertEqual(reads, original_reads)
                if minute == 2:
                    self.assertNotIn(door, reads)
            self.assertEqual(stats["verified"], 4)

    def test_weighted_frontier_waypoints_and_ties_match_exact_probe_order(self):
        with terrain_worker() as client:
            for k, offset in enumerate(((0, 0), (1, -2), (-40, 40), (39, 39), (100000, -42),
                                        (-10**15, 4), (-37, 32), (13, -15), (35, 0))):
                goal = START.moved(*offset)
                target = _target(START, goal, k % 2)
                left, top = START.x - 40, START.y - 40
                params = array("i", (left % 81, top % 81, *target))
                rows = array("i", [10]) * 6561
                if k >= 3:
                    for i in range(6561):
                        rows[i] = (0, 8, 8, 10, 12, 28, 0, 16)[(i*i + 31*i + 11*k) % 13 % 8]
                if k == 8:
                    rows[goal.x % 81 + 81 * (goal.y % 81)] = 0
                probes = {}

                def cost(p):
                    step = rows[p.x % 81 + 81 * (p.y % 81)]
                    probes[p.x - left + 81 * (p.y - top)] = step
                    return step

                expected = ai.local_path(START, goal, cost, 1000, goal_radius=k % 2, min_cost=8, waypoint=True)
                reply, _ = client.simulation("ws_outdoor_v1", params, rows, 5002)
                trace, path = _decode(reply, target)
                with self.subTest(offset=offset):
                    self.assertEqual(list(trace.items()), list(probes.items()))
                    self.assertEqual([WorldPos(left + i % 81, top + i // 81) for i in path], expected)

    def test_ground_precedence_and_thresholds(self):
        sim, _, _ = _fixture()
        state = sim.state
        key = walking.pos_key(START.x, START.y, 0)
        physical = SimpleNamespace(cell_at=lambda p: cell)
        cell = SimpleNamespace()
        original = walking.ground_cost
        with terrain_worker() as client, outdoor_batches(sim, client, verify=True):
            for flags in range(1024):
                state.fires[key] = SimpleNamespace(intensity=flags & 1)
                amount = 220 if flags & 8 else 120 if flags & 16 else 119
                state.fluids[key] = SimpleNamespace(amount=amount)
                crossing = "bridge" if flags & 2 else "ford" if flags & 4 else ""
                cell.road_ids = ["road"] if flags & 32 else []
                tags = {t for bit, t in ((64, "wetland"), (128, "rock"), (256, "soil")) if flags & bit}
                args = state, physical, START, tags, crossing, bool(flags & 512)
                self.assertEqual(walking.ground_cost(*args), original(*args))
