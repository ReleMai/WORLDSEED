import sys
import unittest
from struct import pack
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools.bench_blood_flow import compare
from tools.blood_flow import worker
from worldseed.world.hydrology import HydrologyGenerator


class FlowProtocolTests(unittest.TestCase):
    def test_invalid_inputs_never_reach_worker(self):
        pipe = Mock()
        for width, height in ((0, 1), (-1, -1), (1, 0), (worker.MAX_CELLS + 1, 1)):
            values = [0] * (width * height)
            with self.assertRaises(ValueError):
                worker._assign(pipe, values, values, values, width, height)
        with self.assertRaises(ValueError):
            worker._assign(pipe, [0], [0], [], 1, 1)
        for value in (-2**31 - 1, 2**31):
            with self.assertRaises(OverflowError):
                worker._assign(pipe, [value], [0], [-1], 1, 1)
        pipe.send_bytes.assert_not_called()

    def test_incomplete_or_out_of_range_reply_is_rejected(self):
        pipe = Mock()
        for payload in (b"", pack("=i", -2), pack("=i", 1)):
            pipe.recv_bytes.return_value = worker.DURATION.pack(1) + payload
            with self.assertRaises(ValueError):
                worker._assign(pipe, [0], [0], [-1], 1, 1)

    def test_timeout_and_worker_exit_abort_measurement(self):
        pipe = Mock()
        pipe.poll.return_value = False
        with self.assertRaises(TimeoutError):
            worker._receive(pipe, 8)
        pipe.poll.return_value = True
        pipe.recv_bytes.side_effect = EOFError
        with self.assertRaises(RuntimeError):
            worker._receive(pipe, 8)

    def test_benchmark_rejects_mismatch_even_if_sliced_domains_match(self):
        results = [([1, -1], (), {}), ([-1, -1], (), {})]
        with patch("tools.bench_blood_flow._generate", side_effect=results):
            with self.assertRaisesRegex(ValueError, "Blood result differs"):
                compare(None, Mock(), 1, "test", 9, 2, True)


@unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "optional Blood DLL unavailable")
class BloodFlowTests(unittest.TestCase):
    def test_flats_and_ties_preserve_inputs(self):
        parent = [-1] * 9
        parent[4] = 7
        elevation = [-3, -8, -8, 0, 2, 0, 0, 0, 0]
        with worker.flow_worker() as assign:
            # Equal filled heights retain the flood parent. Lower neighbors
            # tie first on raw elevation and then on row-major position.
            for filled, expected in (([2] * 9, 7), ([-2] * 3 + [2] * 6, 1)):
                before = (elevation.copy(), filled.copy(), parent.copy())
                flow, elapsed = assign(elevation, filled, parent, 3, 3)
                self.assertEqual(flow, [-1] * 4 + [expected] + [-1] * 4)
                self.assertGreaterEqual(elapsed, 0)
                self.assertEqual((elevation, filled, parent), before)

    def test_flooded_grids_match_python(self):
        planner = HydrologyGenerator(SimpleNamespace(world_seed=b"blood-flow"))
        with worker.flow_worker() as assign:
            for width, height in ((1, 1), (1, 9), (7, 2), (5, 13), (144, 80), (256, 256)):
                with self.subTest(width=width, height=height):
                    elevation = [((i * i + 17 * i) % 103 - 51) * 1000 for i in range(width * height)]
                    grid = (width, height, -72, 8)
                    filled, parent, _ = planner._priority_flood(elevation, *grid)
                    expected = planner._assign_flow(elevation, filled, parent, *grid)
                    flow, _ = assign(elevation, filled, parent, width, height)
                    self.assertEqual(flow, expected)
