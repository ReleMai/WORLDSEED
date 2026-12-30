from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.buildings import building_batches
from tools.blood_terrain.worker import DURATION, LIBRARY, TerrainClient, terrain_worker
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


def _planner():
    world = SimpleNamespace(generator=SimpleNamespace(world_seed=b"worksites"), delta_source=None)
    return SettlementSkeletonPlanner(world)


class WorksiteProtocolTests(unittest.TestCase):
    def test_rejects_invalid_buffers_before_sending(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        pair = array("i", [0, 0])
        for cells, streets in ((pair[:0], pair), (pair[:1], pair), (pair, pair[:1]),
                               (pair * 4097, pair), (pair, pair * 16385),
                               (array("q", pair), pair), (pair, array("q", pair))):
            with self.assertRaises(ValueError):
                client.worksite(cells, streets)
        pipe.send_bytes.assert_not_called()

    def test_rejects_truncated_and_out_of_range_indices(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        pair = array("i", [0, 0])
        valid = array("i", [0, 0, 0, 0] + [-1] * 11)
        for index, value in ((0, -1), (1, 1), (2, 1), (3, -3), (14, 1)):
            bad = valid[:]
            bad[index] = value
            pipe.recv_bytes.return_value = DURATION.pack(7) + bad.tobytes()
            with self.assertRaises(ValueError):
                client.worksite(pair, pair)
        pipe.recv_bytes.return_value = DURATION.pack(7) + valid[:-1].tobytes()
        with self.assertRaises(ValueError):
            client.worksite(pair, pair)

    def test_wide_coordinates_use_python_and_restore_planner(self):
        planner, client = _planner(), Mock()
        geometry, targets = planner._worksite_geometry, planner._service_targets
        cells, roads = {(-32768, 0), (-32768, 1)}, {(0, 1)}
        with building_batches(planner, client, verify=True) as stats:
            self.assertEqual(planner._worksite_geometry(cells, roads), geometry(cells, roads))
        self.assertEqual(stats["fallback"], 1)
        client.worksite.assert_not_called()
        self.assertEqual((planner._worksite_geometry, planner._service_targets), (geometry, targets))

    def test_rejects_an_interior_gate(self):
        planner, client = _planner(), Mock()
        client.worksite.return_value = (array("i", [0, 0, 0, -2] + [-1] * 11), 7)
        with building_batches(planner, client), self.assertRaises(ValueError):
            planner._worksite_geometry({(0, 0)}, set())


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodWorksiteTests(unittest.TestCase):
    def test_rebased_plot_and_road_targets_match_planner(self):
        planner = _planner()
        geometry, targets = planner._worksite_geometry, planner._service_targets
        cells = {(x, y) for x in range(-903, -898) for y in range(-701, -696)} - {(-903, -701)}
        roads = {(x, -702) for x in range(-910, -890)}
        with terrain_worker() as client, building_batches(planner, client, verify=True) as stats:
            boundary, center, gate, far = planner._worksite_geometry(cells, roads)
            self.assertEqual((boundary, center, gate, far), geometry(cells, roads))
            for point in boundary:
                self.assertEqual(planner._service_targets(point, roads, 48), targets(point, roads, 48))
            self.assertEqual(stats["targets"], len(boundary))
            for point, streets, limit in ((center, roads, 48), (gate, roads.copy(), 48), (gate, roads, 1)):
                self.assertEqual(planner._service_targets(point, streets, limit), targets(point, streets, limit))
            self.assertEqual(stats["targets"], len(boundary))
            # Replacing the parcel invalidates the previous boundary even with the same roads.
            other = {(-910, -710)}
            self.assertEqual(planner._worksite_geometry(other, roads), geometry(other, roads))
            self.assertEqual(planner._service_targets(gate, roads, 48), targets(gate, roads, 48))
            self.assertEqual(stats["targets"], len(boundary))
            self.assertEqual(planner._worksite_geometry(cells, set()), geometry(cells, set()))
        self.assertEqual((stats["worksites"], stats["verified_sites"]), (3, 3))
        self.assertEqual(stats["verified_targets"], 2 * len(boundary) + 1)
