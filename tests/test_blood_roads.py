from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.worker import DURATION, LIBRARY, TerrainClient, terrain_worker
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


def _python_path(width, height, start, goal, costs, origin):
    """Run the game's heap search on the same costs, in world coordinates."""
    left, top = origin

    def point(i):
        return left + i % width, top + i // width

    def index(x, y):
        return (y - top) * width + x - left

    def road_cost(x, y, existing):
        return costs[index(x, y)] or None

    world = SimpleNamespace(generator=SimpleNamespace(world_seed=b"road-parity"), delta_source=None)
    planner = SettlementSkeletonPlanner(world)
    bounds = (left, top, left + width - 1, top + height - 1)
    with patch.object(planner, "_road_cost", road_cost):
        path = planner._path(point(start), point(goal), bounds, set())
    return [index(x, y) for x, y in path]


class RoadProtocolTests(unittest.TestCase):
    def test_invalid_requests_never_reach_worker(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for width, height, start, goal, size in (
            (0, 1, 0, 0, 0), (1, 0, 0, 0, 0), (-1, -1, 0, 0, 1),
            (513, 1, 0, 1, 513), (1, 513, 0, 1, 513),
            (3, 2, -1, 5, 6), (3, 2, 6, 5, 6), (3, 2, 0, -1, 6), (3, 2, 0, 6, 6),
            (3, 2, 0, 4, 5), (3, 2, 0, 4, 7),
        ):
            with self.subTest(shape=(width, height), start=start, goal=goal, size=size):
                with self.assertRaises(ValueError):
                    client.roads(width, height, start, goal, array("i", [10]) * size)
        for costs in (array("q", [1, 2]), array("i", [-1, 10]), array("i", [10, 1025])):
            with self.subTest(costs=costs), self.assertRaises(ValueError):
                client.roads(2, 1, 0, 1, costs)
        pipe.send_bytes.assert_not_called()

    def test_rejects_short_replies_bad_lengths_and_invalid_path_indices(self):
        pipe = Mock()
        pipe.poll.return_value = True
        client = TerrainClient(pipe)
        costs = array("i", [10, 3, 10])
        for values in ([3, 0, 1], [-1, 0, 1, 2], [4, 0, 1, 2], [3, 0, -1, 2],
                       [3, 0, 3, 2], [2, 1, 2, 0], [2, 0, 1, 0]):
            pipe.recv_bytes.return_value = DURATION.pack(7) + array("i", values).tobytes()
            with self.subTest(reply=values), self.assertRaises(ValueError):
                client.roads(3, 1, 0, 2, costs)
        pipe.recv_bytes.return_value = DURATION.pack(7) + array("i", [3, 0, 1, 2]).tobytes()
        self.assertEqual(client.roads(3, 1, 0, 2, costs), ([0, 1, 2], 7))


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodRoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())

    def check_path(self, width, height, start, goal, costs, origin=(-514, -2)):
        expected = _python_path(width, height, start, goal, costs, origin)
        actual, elapsed = self.client.roads(width, height, start, goal, costs)
        self.assertGreaterEqual(elapsed, 0)
        self.assertEqual(len(actual), len(expected))
        for i, (a, b) in enumerate(zip(actual, expected)):
            if a != b:
                self.fail(f"Road cell {i} differs: Blood returned {a}, Python returned {b}")
        return actual

    def test_endpoints_blocked_cells_and_row_boundaries(self):
        for width, height, start, goal, costs in (
            (1, 1, 0, 0, [10]), (1, 1, 0, 0, [0]),
            (1, 4, 3, 0, [1, 1024, 3, 0]), (4, 1, 0, 3, [1, 1, 1, 0]),
            (3, 2, 2, 3, [0, 0, 1, 1, 0, 0]),  # no wrapping between rows
            (2, 2, 0, 3, [1, 0, 0, 1]),  # no diagonal moves
            (3, 3, 0, 8, [10, 10, 10, 0, 0, 0, 10, 10, 10]),
        ):
            with self.subTest(shape=(width, height), start=start, goal=goal, costs=costs):
                self.check_path(width, height, start, goal, array("i", costs))

    def test_ties_and_reopened_existing_road_follow_python_heap_order(self):
        for origin in ((-700, -900), (-2, -1), (500, 700)):
            with self.subTest(origin=origin):
                flat = array("i", [10]) * 20
                self.check_path(5, 4, 0, 19, flat, origin)
                self.check_path(5, 4, 19, 0, flat, origin)
                # The heuristic costs 8 per step. The cheaper 3-cost detour
                # reaches cell 7 after it has already been removed from the heap.
                costs = array("i", [3, 3, 3, 0, 0, 10, 12, 3, 20, 20])
                path = self.check_path(5, 2, 5, 9, costs, origin)
                self.assertEqual(path, [5, 0, 1, 2, 7, 8, 9])

    def test_repeated_searches_on_mixed_rectangular_grids(self):
        choices = (0, 1, 3, 3, 10, 10, 12, 36, 100, 1024)
        for width, height in ((13, 7), (32, 41), (111, 89)):
            n = width * height
            costs = array("i", (choices[(i * 7 + (i // width) * 13 + i * i // 17) % len(choices)]
                                for i in range(n)))
            for start, goal in ((0, n - 1), (n - 1, 0), (width - 1, n - width), (0, n - 1)):
                costs[start] = costs[goal] = 10
                with self.subTest(shape=(width, height), start=start, goal=goal):
                    self.check_path(width, height, start, goal, costs)

    def test_maximum_grid_with_long_switchbacks(self):
        # A single corridor longer than 65,535 cells exercises full-width
        # parent indexes, path lengths and accumulated costs.
        width = height = 512
        costs = array("i", [0]) * (width * height)
        for y in range(0, height, 2):
            costs[y * width:(y + 1) * width] = array("i", [1024]) * width
            end = width - 1 if y % 4 == 0 else 0
            costs[(y + 1) * width + end] = 1024
        path = self.check_path(width, height, 0, (height - 1) * width, costs)
        self.assertEqual(len(path), (width + 1) * (height // 2))
