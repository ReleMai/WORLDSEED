from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.buildings import building_batches
from tools.blood_terrain.worker import DURATION, FRONTAGE_STRIDE, LIBRARY, TerrainClient, terrain_worker
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


def _planner():
    world = SimpleNamespace(generator=SimpleNamespace(world_seed=b"frontage"), delta_source=None)
    return SettlementSkeletonPlanner(world)


class FrontageProtocolTests(unittest.TestCase):
    def test_invalid_grids_and_starts_do_not_reach_worker(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for width, height, grid, starts in (
            (0, 1, b"", [0]), (1, 0, b"", [0]),
            (129, 1, bytes(129), [0]), (1, 129, bytes(129), [0]),
            (2, 1, bytes(1), [0]), (2, 1, bytes(3), [0]), (2, 1, bytes([1, 3]), [0]),
            (2, 1, array("i", [1, 2]), [0]),
            (2, 1, bytes(2), []), (2, 1, bytes(2), [0] * 129),
            (2, 1, bytes(2), [-1]), (2, 1, bytes(2), [0, 2]),
        ):
            with self.subTest(width=width, height=height, starts=starts), self.assertRaises(ValueError):
                client.frontages(width, height, grid, array("i", starts))
        with self.assertRaises(ValueError):
            client.frontages(1, 1, bytes(1), array("q", [0]))
        pipe.send_bytes.assert_not_called()

    def test_rejects_short_replies_and_invalid_second_path(self):
        pipe = Mock()
        pipe.poll.return_value = True
        client = TerrainClient(pipe)
        starts = array("i", [0, 1])
        grid = bytearray([1, 1, 2])
        values = array("i", [0]) * (2 * FRONTAGE_STRIDE)
        values[:4] = array("i", [3, 0, 1, 2])
        values[FRONTAGE_STRIDE:FRONTAGE_STRIDE + 3] = array("i", [2, 1, 2])
        reply = DURATION.pack(12) + values.tobytes()
        pipe.recv_bytes.return_value = reply[:-1]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            client.frontages(3, 1, grid, starts)
        for offset, value in ((0, 0), (0, FRONTAGE_STRIDE), (1, 0), (2, -1), (2, 3)):
            bad = values[:]
            bad[FRONTAGE_STRIDE + offset] = value
            pipe.recv_bytes.return_value = DURATION.pack(12) + bad.tobytes()
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                client.frontages(3, 1, grid, starts)
        pipe.recv_bytes.return_value = reply
        paths, elapsed = client.frontages(3, 1, grid, starts)
        self.assertEqual([list(path) for path in paths], [[0, 1, 2], [1, 2]])
        self.assertEqual(elapsed, 12)

    def test_empty_and_oversize_requests_keep_python_results(self):
        planner = _planner()
        original = planner._facade_frontages
        client = Mock()
        with building_batches(planner, client, verify=True) as stats:
            self.assertEqual(list(planner._facade_frontages(iter(()), set(), set(), set())), [])
            for starts, parcel in (([(0, 0)] * 129, {(0, 0)}), ([(0, 0)], {(0, 0), (180, 0)})):
                args = {(1, 0)}, parcel, set()
                actual = list(planner._facade_frontages(iter(starts), *args))
                self.assertEqual(actual, list(original(iter(starts), *args)))
            self.assertEqual(stats["facades"], 0)
            self.assertEqual(stats["fallback"], 2)
        self.assertEqual(planner._facade_frontages, original)
        client.frontages.assert_not_called()

    def test_verify_catches_missing_road_and_restores_planner(self):
        planner = _planner()
        original = planner._facade_frontages
        client = Mock()
        client.frontages.side_effect = lambda w, h, grid, starts: ([[starts[0]]], 3)
        with self.assertRaisesRegex(AssertionError, "frontage"):
            with building_batches(planner, client, verify=True):
                list(planner._facade_frontages(iter([(0, 0)]), {(1, 0)}, {(0, 0)}, set()))
        self.assertEqual(planner._facade_frontages, original)

    def test_bad_response_is_not_a_rejected_building_lot(self):
        planner = _planner()
        client = Mock()
        client.frontages.side_effect = ValueError("invalid frontage length")
        with building_batches(planner, client), self.assertRaisesRegex(RuntimeError, "frontage batch"):
            list(planner._facade_frontages(iter([(0, 0)]), {(1, 0)}, {(0, 0)}, set()))


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodFrontageTests(unittest.TestCase):
    def test_door_order_road_ties_blockers_and_search_limits_match_planner(self):
        planner = _planner()
        original = planner._facade_frontages
        square = {(x, y) for y in range(-18, 19) for x in range(-18, 19)}
        cases = [
            # Signed coordinates, ties, a blocked road, duplicates and a distant road.
            ([(-66, 63), (-66, 62), (-66, 63)], {(-66, 62), (-65, 63), (200, 300)},
             {(-66, 63), (-65, 63)}, {(-66, 62)}),
            # Each off-parcel start is legal only for its own search.
            ([(0, 0), (1, 0)], {(2, 0)}, {(0, 1)}, set()),
            # Long winding path within the displacement limit.
            ([(0, 0), (4, 0)], {(0, 2)}, {(x, y) for x in range(11) for y in range(3)},
             {(x, 1) for x in range(10)}),
            ([(0, 0), (1, 0)], {(19, 0)}, {(x, 0) for x in range(19)}, set()),
            # Two successive dequeue positions straddle the 512-cell cutoff.
            ([(0, 0)], {(14, 1)}, square, set()),
            ([(0, 0)], {(13, 2)}, square, set()),
        ]
        with terrain_worker() as client, building_batches(planner, client, verify=True) as stats:
            for starts, roads, parcel, footprint in cases:
                expected = list(original(iter(starts), roads, parcel, footprint))
                actual = list(planner._facade_frontages(iter(starts), roads, parcel, footprint))
                self.assertEqual(actual, expected, starts)
            self.assertEqual(stats["facades"], len(cases))
            self.assertEqual(stats["paths"], sum(len(case[0]) for case in cases))
            self.assertEqual(stats["verified_paths"], stats["paths"])
            self.assertEqual(stats["fallback"], 0)
        self.assertEqual(planner._facade_frontages, original)
