from array import array
from dataclasses import replace
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.buildings import building_batches
from tools.blood_terrain.construction import construction_batches
from tools.blood_terrain.worker import DURATION, LIBRARY, TerrainClient, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner, analyze_building
from worldseed.world.regional_plan import LandUseParcel, RoadSegmentPlan


def _planner(registry=None, version=17):
    fields = SimpleNamespace(open_water=False, slope=3, flood_risk=12)
    world = SimpleNamespace(generator=SimpleNamespace(world_seed=b"worldseed"), delta_source=None,
                            registry=registry, environment_at=lambda p: fields)
    return SettlementSkeletonPlanner(world, version)


def _partition(x, y, width=7):
    interior = {(x + dx, y + dy) for dx in range(1, width - 1) for dy in range(1, 4)}
    footprint = {(x + dx, y + dy) for dx in range(width) for dy in range(5)}
    split = x + width // 2
    exterior = {(x + 1, y + 4)}
    doors = exterior | {(split, y + 2)}
    walls = ((footprint - interior) | {(split, y + dy) for dy in range(1, 4)}) - doors
    landing = x + 1, y + 3
    return walls, doors, interior, exterior, {landing}, landing, split


class ConstructionTests(unittest.TestCase):
    def test_partition_geometry_and_clearance_match_building_analysis(self):
        args = _partition(-35, 31)
        walls, doors, interior, exterior, _, landing, split = args
        layout = _planner()._construction_layout(*args)
        result = analyze_building("building", wall_cells=walls, door_cells=doors,
                                  floor_cells=interior, roof_cells=interior)
        self.assertEqual([set(r.cells) for r in result.rooms], layout.rooms[2])
        self.assertEqual(set(result.exterior_doorways), exterior)
        self.assertEqual(result.interior_area, 12)
        self.assertEqual(dict(layout.walls)[split, 31], "reinforced")
        self.assertEqual(dict(layout.walls)[-35, 31], "corner")
        self.assertIn(landing, layout.clearance)
        self.assertEqual(layout.fixtures, [("primary", (-33, 32)), ("secondary", (-30, 32))])

    def test_rejects_bad_grid_landing_and_truncated_or_invalid_response(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        cells = array("i", [0]) * 9
        cells[4] = 12
        for args in ((3, 3, 3, -1, cells), (3, 3, 9, -1, cells), (3, 3, 4, 3, cells),
                     (3, 3, 4, -1, cells[:-1]), (3, 3, 4, -1, array("q", cells)),
                     (33, 3, 4, -1, array("i", [12]) * 99), (3, 3, 4, -1, array("i", [44]) * 9)):
            with self.subTest(shape=args[:4]), self.assertRaises(ValueError):
                client.construction(*args)
        pipe.send_bytes.assert_not_called()
        pipe.poll.return_value = True
        for output in ((-1, -1) + (0,) * 8, (9, -1) + (0,) * 9, (-1, -1) + (-1,) * 9):
            pipe.recv_bytes.return_value = DURATION.pack(5) + array("i", output).tobytes()
            with self.assertRaises(ValueError):
                client.construction(3, 3, 4, -1, cells)

    def test_legacy_or_wide_layout_keeps_python_geometry(self):
        client = Mock()
        for version, width in ((14, 7), (17, 31)):
            planner = _planner(version=version)
            args = _partition(0, 0, width)
            expected = planner._construction_layout(*args)
            with construction_batches(planner, client) as stats:
                self.assertEqual(planner._construction_layout(*args), expected)
                self.assertEqual(stats["fallback"], 1)
        client.construction.assert_not_called()

    def test_access_membership_and_worker_failure_restore_original_planner(self):
        planner = _planner()
        planner._access_reserved = {(3, 1), (4, 1)}
        client = Mock()
        client.construction.side_effect = TimeoutError("worker stopped")
        before = planner._construction_layout, planner._access_obstacles, planner._wall_piece_for
        with self.assertRaisesRegex(TimeoutError, "worker stopped"):
            with construction_batches(planner, client, verify=True):
                obstacles = planner._access_obstacles({(1, 1)}, {(1, 1), (3, 1)})
                self.assertIn((1, 1), obstacles)
                self.assertIn((4, 1), obstacles)
                self.assertNotIn((3, 1), obstacles)
                planner._construction_layout(*_partition(-8, 0))
        self.assertEqual(before, (planner._construction_layout, planner._access_obstacles,
                                  planner._wall_piece_for))


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodConstructionTests(unittest.TestCase):
    def test_regional_layout_matches_python_on_nontrivial_partition(self):
        args = _partition(-174, 210, 11)
        for version in (25,26):
            planner = _planner(version=version)
            expected = planner._construction_layout(*args)
            with terrain_worker() as client, construction_batches(planner, client, verify=True) as stats:
                self.assertEqual(planner._construction_layout(*args), expected)
                self.assertEqual(stats["verified"], 1)

    def test_native_rooms_across_signed_coordinates_and_maximum_width(self):
        planner = _planner()
        cases = [_partition(-65, 0), _partition(2**40, -2**40, 30)]
        expected = [planner._construction_layout(*args) for args in cases]
        with terrain_worker() as client, construction_batches(planner, client, verify=True) as stats:
            for args, layout in reversed(list(zip(cases, expected))):
                self.assertEqual(planner._construction_layout(*args), layout)
            self.assertEqual(stats["rooms"], 4)
            self.assertEqual(stats["verified"], 2)

    def test_complete_structure_piece_room_and_service_road_order(self):
        planner = _planner(ContentRegistry.load(DATA_DIR))

        def build(function, size, large, reverse=False):
            cells = [(x - 65, y + 32) for x in range(size) for y in range(size)]
            ordered = cells[::-1] if reverse else cells
            parcel = LandUseParcel("plot", "town", ordered.copy())
            roads = [RoadSegmentPlan("street", polyline=[(x - 65, 32 + size) for x in range(size)])]
            result = planner._plan_building(parcel, roads, slot="building", function=function,
                                            archetype="mining", large=large)
            self.assertIsNotNone(result)
            structure, rooms, pieces = result
            self.assertEqual(structure.piece_ids, [p.uid for p in pieces])
            self.assertEqual(structure.room_ids, [r.uid for r in rooms])
            self.assertEqual(parcel.cells, ordered)
            return result, replace(parcel, cells=cells), roads

        cases = [("residence", 5, False), ("smithy", 9, True), ("inn", 11, True)]
        expected = [build(*case) for case in cases]
        with (terrain_worker() as client, building_batches(planner, client, verify=True),
              construction_batches(planner, client, verify=True) as stats):
            for case, control in zip(cases, expected):
                self.assertEqual(build(*case, reverse=True), control)
            self.assertEqual(stats["batches"], len(cases))
            self.assertEqual(stats["verified"], len(cases))
            self.assertEqual(stats["fallback"], 0)
