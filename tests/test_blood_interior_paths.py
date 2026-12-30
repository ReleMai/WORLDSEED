from array import array
from copy import deepcopy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.interior_paths import interior_batches
from tools.blood_terrain.worker import LIBRARY, TerrainClient, terrain_worker
from worldseed.systems import interiors
from worldseed.systems.interior_state import InteriorFurniture, InteriorPlan, InteriorRect, InteriorRoom


START = (1000, 3000)
TARGET = (7000, 3000)
UPPER = [(3395, 1995), (4605, 1995), TARGET]


def _fixture():
    plan = InteriorPlan("floor", "home", "door", -129, 900, 0, 8000, 6000,
                        walls=[InteriorRect(3600, 2200, 800, 1600)], version=4)
    sim = SimpleNamespace(state=SimpleNamespace(interiors={plan.uid: plan}))
    return sim, plan


def _reply(points):
    values = array("i", [0]) * 361
    values[0] = -1 if points is None else len(points)
    for i, (x, y) in enumerate(points or ()):
        values[1 + 2 * i], values[2 + 2 * i] = x, y
    return memoryview(values), 19


def _workshop():
    sim, plan = _fixture()
    sim.state.interior_actors = {}
    sim.interiors = interiors.InteriorSystem(sim)
    plan.entry_x, plan.entry_y = 500, 500
    plan.version = 5
    plan.walls = [InteriorRect(0, 2701, 8000, 10)]
    cabinet = InteriorFurniture("item", "cabinet", 2000, 2000, 801, 701)
    plan.furniture.append(cabinet)
    return sim, plan, cabinet


class InteriorAdapterTests(unittest.TestCase):
    def test_approach_cache_includes_missing_corners_and_keeps_fixture_order(self):
        sim, plan, cabinet = _workshop()
        choose = sim.interiors.fixture_target
        self.assertEqual(choose(plan, cabinet), (3051, 2350))
        plan.rooms.append(InteriorRoom("floor:wing:1", "Wing", InteriorRect(3000, 2600, 100, 3400)))
        self.assertEqual(choose(plan, cabinet), (2400, 1750))
        plan.rooms.clear()
        self.assertEqual(choose(plan, cabinet), (3051, 2350))
        plan.walls.clear()
        self.assertEqual(choose(plan, cabinet), (2400, 2951))

    def test_invalid_worker_cannot_deny_storage_or_route_through_wall(self):
        for face in ((-1, -1), (2400, 2951), (99, 99)):
            sim, plan, cabinet = _workshop()
            client = Mock()
            route, _ = _reply(None if face == (-1, -1) else [(500, 500)])
            client.simulation.return_value = (array("i", (*face, *route)), 12)
            with self.subTest(face=face), interior_batches(sim, client) as stats:
                self.assertEqual(sim.interiors.fixture_target(plan, cabinet), (3051, 2350))
            self.assertEqual(stats["errors"], 1)
            self.assertNotIn("fixture_use_position", vars(sim.interiors))

    def test_first_approach_requires_matching_geometry_and_copies_results(self):
        for obstructed in (True, False):
            sim, plan = _fixture()
            draft = deepcopy(plan)
            client = Mock()
            client.interior.side_effect = [_reply(UPPER), _reply(None)]
            drafts = {draft.uid: draft}
            with interior_batches(sim, client, verify=True, drafts=drafts) as stats:
                interiors.interior_path(draft, START, TARGET).clear()
                drafts.clear()
                if obstructed:
                    plan.furniture.append(InteriorFurniture("item", "bench", 6500, 2500, 800, 800))
                self.assertEqual(interiors.interior_path(plan, START, TARGET), None if obstructed else UPPER)
            self.assertEqual(stats["staged"], 1)
            self.assertEqual(stats["reused"], int(not obstructed))
            self.assertEqual(client.interior.call_count, 2 if obstructed else 1)

    def test_each_query_reads_current_furniture_and_floor_voids(self):
        sim, plan = _fixture()
        plan.version = 5
        plan.rooms.append(InteriorRoom("floor:wing:1", "Wing", InteriorRect(3400, 1000, 550, 4000)))
        cabinet = InteriorFurniture("item", "cabinet", 6500, 2500, 800, 800, solid=False)
        plan.furniture.append(cabinet)
        client = Mock()
        client.interior.side_effect = [_reply(UPPER), _reply(None)]
        with interior_batches(sim, client, verify=True) as stats:
            self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
            cabinet.solid = True
            self.assertIsNone(interiors.interior_path(plan, START, TARGET))
        first, second = client.interior.call_args_list
        self.assertEqual(list(first.args[0]), [8000, 6000, 180, *START, *TARGET, 1])
        self.assertEqual(list(first.args[1]), [3600, 2200, 800, 1600, 3400, 0, 550, 1000, 3400, 5000, 550, 1000])
        self.assertEqual(second.args[0][-1], 2)
        self.assertEqual(list(second.args[1][4:8]), [6500, 2500, 800, 800])
        self.assertEqual((stats["verified"], stats["points"], stats["dll_ns"]), (2, 3, 38))

    def test_unregistered_or_unsupported_floors_use_only_python(self):
        sim, plan = _fixture()
        client = Mock()
        with interior_batches(sim, client) as stats:
            self.assertEqual(interiors.interior_path(deepcopy(plan), START, TARGET), UPPER)
            plan.layout_id = "core:modular_home"
            self.assertIsNone(interiors.interior_path(plan, START, TARGET))
            plan.layout_id = ""
            plan.width = 1_000_001
            self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
            plan.width = 8000
            plan.walls *= 257
            self.assertEqual(interiors.interior_path(plan, START, START), [])
            plan.walls.clear()
            self.assertEqual(interiors.interior_path(plan, START, TARGET), [TARGET])
        self.assertEqual(stats["fallback"], 4)
        client.interior.assert_not_called()

    def test_unsupported_geometry_never_reaches_worker(self):
        sim, plan = _fixture()
        client = Mock()
        with interior_batches(sim, client) as stats:
            self.assertEqual(interiors.interior_path(plan, (1000.0, 3000), TARGET), UPPER)
            self.assertIsNone(interiors.interior_path(plan, (-1_000_001, 0), TARGET))
            plan.version = 6
            self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
            plan.version = 5
            plan.rooms = [InteriorRoom("floor:wing:1", "Wing", InteriorRect(3400, 1000, 550, 4000))] * 128
            # 256 floor voids plus a wall would exceed the rectangle budget.
            self.assertEqual(interiors.interior_path(plan, START, START), [])
            plan.rooms = [InteriorRoom("room", "Room", InteriorRect(0, 0, 8000, 6000))] * 257
            self.assertEqual(interiors.interior_path(plan, START, START), [])
            plan.rooms.clear()
            plan.walls[0].w = 0
            self.assertEqual(interiors.interior_path(plan, START, START), [])
        client.interior.assert_not_called()
        self.assertEqual(stats["fallback"], 6)

    def test_unreachable_reply_cannot_close_a_clear_route(self):
        sim, plan = _fixture()
        client = Mock()
        client.interior.return_value = _reply(None)
        with interior_batches(sim, client) as stats:
            self.assertEqual(interiors.interior_path(plan, (1000, 1000), (7000, 1000)), [(7000, 1000)])
        self.assertEqual(stats["errors"], 1)

    def test_failure_or_bad_path_disables_worker_and_reuses_original(self):
        sim, plan = _fixture()
        original = interiors.interior_path
        for reply in (TimeoutError("lost worker"), _reply([TARGET]), _reply([START, *UPPER]),
                      _reply([(3395, 1995)]), ([-2], 1)):
            client = Mock()
            client.interior.side_effect = [reply]
            with self.subTest(reply=reply), interior_batches(sim, client) as stats:
                self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
                self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
                client.interior.assert_called_once()
                self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))
            self.assertIs(interiors.interior_path, original)

    def test_exact_verification_rejects_collision_free_alternative(self):
        sim, plan = _fixture()
        client = Mock()
        client.interior.return_value = _reply([(3395, 4005), (4605, 4005), TARGET])
        original = interiors.interior_path
        with self.assertRaisesRegex(AssertionError, "Interior path mismatch"), interior_batches(sim, client, True):
            interiors.interior_path(plan, START, TARGET)
        self.assertIs(interiors.interior_path, original)

    def test_bad_buffer_shapes_and_solid_count_never_reach_pipe(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for n, m in ((7, 4), (9, 4), (8, 0), (8, 5), (8, 1028)):
            with self.subTest(params=n, rects=m), self.assertRaises(ValueError):
                client.interior(array("i", [1]) * n, array("i", [1]) * m)
        for solid_count in (-1, 2):
            with self.assertRaises(ValueError):
                client.interior(array("i", [1] * 7 + [solid_count]), array("i", [1]) * 4)
        for a, b in (("q", "i"), ("i", "q")):
            with self.assertRaises(ValueError):
                client.interior(array(a, [1]) * 8, array(b, [1]) * 4)
        pipe.send_bytes.assert_not_called()


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodInteriorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())

    def test_npc_storage_face_checks_every_reachable_side_and_returns_actual_route(self):
        sim, plan, cabinet = _workshop()
        choose = sim.interiors.fixture_target
        with interior_batches(sim, self.client, verify=True) as stats:
            self.assertEqual(choose(plan, cabinet), (3051, 2350))
            plan.rooms.append(InteriorRoom("floor:wing:1", "Wing", InteriorRect(3000, 2600, 100, 3400)))
            self.assertEqual(choose(plan, cabinet), (2400, 1750))
            plan.walls.append(InteriorRect(2100, 1600, 600, 100))
            self.assertEqual(choose(plan, cabinet), (1750, 2350))
            plan.walls.append(InteriorRect(1000, 0, 100, 6000))
            self.assertIsNone(choose(plan, cabinet))
            plan.rooms.clear()
            plan.walls.clear()
            self.assertEqual(choose(plan, cabinet), (2400, 2951))
            self.assertEqual(choose(plan, cabinet), (2400, 2951))
        self.assertEqual((stats["verified"], stats["approaches"], stats["errors"]), (5, 5, 0))

    def test_tangency_corner_order_duplicates_and_blocked_endpoints(self):
        sim, plan = _fixture()
        plan.walls *= 2
        before = plan.to_dict()
        with interior_batches(sim, self.client, verify=True) as stats:
            self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
            self.assertEqual(interiors.interior_path(plan, START, START), [])
            self.assertEqual(interiors.interior_path(plan, (180, 180), (7820, 180)), [(7820, 180)])
            self.assertIsNone(interiors.interior_path(plan, (179, 180), TARGET))
            self.assertIsNone(interiors.interior_path(plan, START, (4410, 3000)))
            self.assertGreater(len(interiors.interior_path(plan, (1000, 2020), (7000, 2020))), 1)
            self.assertIsNone(interiors.interior_path(plan, (3420, 3000), TARGET))
        self.assertEqual(stats["verified"], 7)
        self.assertEqual(plan.to_dict(), before)

    def test_void_affects_placement_and_furniture_can_close_a_corridor(self):
        sim, plan = _fixture()
        plan.version = 5
        plan.rooms = [InteriorRoom("floor:wing:1", "Wing", InteriorRect(2700, 1200, 1900, 4000))]
        with interior_batches(sim, self.client, verify=True) as stats:
            self.assertIsNone(interiors.interior_path(plan, (3500, 1000), TARGET))
            self.assertEqual(interiors.interior_path(plan, (1000, 1000), (7000, 1000)), [(7000, 1000)])
            plan.furniture = [InteriorFurniture("shelf", "shelf", 3000, 0, 400, 6000)]
            self.assertIsNone(interiors.interior_path(plan, START, TARGET))
            plan.furniture[0].solid = False
            self.assertEqual(interiors.interior_path(plan, START, TARGET), UPPER)
        self.assertEqual(stats["verified"], 4)

    def test_live_route_turns_around_missing_floor_without_changing_placement(self):
        sim, plan = _fixture()
        plan.version = 5
        plan.rooms = [InteriorRoom("floor:wing:1", "Wing", InteriorRect(2700, 1200, 1900, 4000))]
        with interior_batches(sim, self.client, verify=True) as stats:
            a, b = (1000, 1000), (7000, 1000)
            self.assertEqual(interiors.interior_path(plan, a, b), [b])
            path = interiors.interior_path(plan, a, b, walking=True)
            self.assertEqual(path, [(2495, 1405), (4805, 1405), b])
        self.assertEqual((stats["verified"], stats["fallback"], stats["errors"]), (2, 0, 0))

    def test_mixed_corner_graphs_and_large_odd_extents(self):
        sim, plan = _fixture()
        plan.width, plan.height = 900001, 800001
        start, target = (2000, 391721), (889113, 401561)
        with interior_batches(sim, self.client, verify=True) as stats:
            for i in range(12):
                plan.walls = [InteriorRect(389911, 178541, 21773, 401751)]
                for j in range(10):
                    x = 30011 + (i * 12341 + j * 57721) % 779999
                    y = 8003 + (i * 312351 + j * 334921) % 611113
                    plan.walls.append(InteriorRect(x, y, 31057, 51101))
                interiors.interior_path(plan, start, target)
                interiors.interior_path(plan, target, start)
            # Over 180 unique candidate nodes. Preserve the reference truncation.
            plan.walls = [InteriorRect(20000 + x * 60000, 395000 + y * 50000, 21001, 11003)
                          for y in range(5) for x in range(12)]
            interiors.interior_path(plan, (2000, 400000), (889113, 400000))
        self.assertEqual(stats["verified"], 25)
