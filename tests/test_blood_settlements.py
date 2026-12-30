from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.settlements import SiteSampler, road_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


def _fixture(client, prepared=True):
    """Flat terrain with one water cell. Keep the real planner costs and searches."""
    def environment(pos):
        return SimpleNamespace(open_water=(pos.x, pos.y) == (-1, -2), slope=0,
                               flood_risk=0, wetness=0, farmland=0)

    gen = SimpleNamespace(world_seed=b"settlement-roads", version=9, hydrology=None,
                          coast_morphology_version=0, sample_batch=client,
                          environmental_fields=SimpleNamespace(at=environment))
    world = SimpleNamespace(generator=gen, delta_source=None,
                            environment_at=lambda pos: gen.environmental_fields.at(pos))
    system = SimpleNamespace(skeleton_planner=SettlementSkeletonPlanner(world),
                             route_planner=RoutePlanner(world, None, None))
    fields = SiteSampler(gen)
    gen.environmental_fields = fields
    if prepared:
        # Supply prepared block data only. SiteSampler still clips/copies the
        # requested rectangle and selects separate street and route cost lanes.
        dry = array("i", [0] * 12 + [10, 8]) * (64 * 64)
        wet = dry[:]
        i = (62 * 64 + 63) * fields.stride
        wet[i + 11:i + 14] = array("i", [1, 0, 138])
        fields._prepared = lambda x, y: True
        fields._block = lambda domain, x, y: wet if (x, y) == (-64, -64) else dry
    return system, fields


class SettlementAdapterTests(unittest.TestCase):
    def test_existing_and_blocked_overrides_do_not_mutate_cached_costs(self):
        client = Mock()
        client.roads.return_value = ([], 7)
        system, fields = _fixture(client)
        town = system.skeleton_planner
        start, goal, bounds = (-3, -2), (1, -2), (-3, -2, 1, -2)
        existing = {(-2, -2), (-1, -2), (0, -2), (2, -2)}
        blocked = {(0, -2), (-4, -2)}
        with road_batches(system, fields, verify=True) as stats:
            self.assertEqual(town._path(start, goal, bounds, existing, blocked), [])
            self.assertEqual(town._path(start, goal, bounds, set()), [])
        first, second = client.roads.call_args_list
        self.assertEqual(first.args[:4], (5, 1, 0, 4))
        self.assertEqual(list(first.args[-1]), [10, 3, 0, 0, 10])
        self.assertEqual(list(second.args[-1]), [10, 10, 0, 10, 10])
        self.assertEqual((stats["grids"], stats["grid_cells"], stats["verified"]), (1, 5, 2))
        self.assertEqual(stats["dll_ns"], 14)

    def test_missing_fields_and_oversized_bounds_use_original_planners(self):
        client = Mock()
        system, fields = _fixture(client, prepared=False)
        town, routes = system.skeleton_planner, system.route_planner
        start, goal = (-8, -9), (-6, -9)
        blocked = {(-7, -9)}
        bounds = (-8, -10, -6, -9)
        expected = town._path(start, goal, bounds, set(), blocked)
        corridor = routes._local_path(start, goal, (-1, -1), blocked)
        with road_batches(system, fields, verify=True) as stats:
            self.assertEqual(town._path(start, goal, bounds, set(), blocked), expected)
            self.assertEqual(routes._local_path(start, goal, (-1, -1), blocked), corridor)
            self.assertEqual(town._path(start, goal, (-8, -10, 504, -9), set(), blocked), expected)
        self.assertEqual((stats["fallback"], stats["grids"], stats["verified"]), (3, 0, 0))
        client.roads.assert_not_called()

    def test_parity_failure_restores_both_planners_and_environment_cache(self):
        client = Mock()
        client.roads.return_value = ([], 1)
        system, fields = _fixture(client)
        town, routes = system.skeleton_planner, system.route_planner
        street, corridor = town._path, routes._local_path
        cache = town._env_cache
        # A stale cache entry would hide the deliberately wrong empty result.
        cache[(1, 0)] = None
        with self.assertRaisesRegex(AssertionError, "Different road"), road_batches(system, fields, verify=True):
            town._path((0, 0), (1, 0), (0, 0, 1, 0), set())
        self.assertEqual(town._path, street)
        self.assertEqual(routes._local_path, corridor)
        self.assertIs(fields.gen.environmental_fields, fields)
        self.assertIs(town._env_cache, cache)
        self.assertEqual(cache, {(1, 0): None})


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodSettlementRoadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())

    def test_cached_corridor_skips_native_search_and_new_closure_reroutes(self):
        system, fields = _fixture(self.client)
        search = system.route_planner._terrain_path
        args = (-512, -1), (-508, -1), (-1, -1)
        with road_batches(system, fields, verify=True) as stats:
            direct = search(*args, set(), "prepared")
            self.assertEqual(search(*args, set(), "prepared"), direct)
            self.assertEqual(stats["routes"], 1)
            blocked = direct[2]
            self.assertNotIn(blocked, search(*args, {blocked}, "prepared"))
            self.assertEqual(search(*args, set(), "prepared"), direct)
            self.assertEqual(stats["routes"], 2)

    def test_street_reuses_grid_but_reapplies_road_and_obstacle_changes(self):
        system, fields = _fixture(self.client)
        system.route_planner = None
        town = system.skeleton_planner
        start, goal, bounds = (-3, -2), (1, -2), (-3, -3, 1, -1)
        existing = {(x, -1) for x in range(-3, 2)} | {(-1, -2)}
        with road_batches(system, fields, verify=True) as stats:
            upper = town._path(start, goal, bounds, set())
            lower = town._path(start, goal, bounds, existing)
            detour = town._path(start, goal, bounds, existing, {(-1, -1)})
            self.assertEqual(town._path(start, goal, bounds, set()), upper)
        self.assertIn((-1, -3), upper)
        self.assertIn((-1, -1), lower)
        self.assertNotIn((-1, -2), lower)
        self.assertIn((-1, -3), detour)
        self.assertEqual((stats["grids"], stats["roads"], stats["verified"]), (1, 4, 4))

    def test_route_avoid_exempts_endpoints_and_clips_negative_region(self):
        client = Mock(wraps=self.client)
        system, fields = _fixture(client)
        town, routes = system.skeleton_planner, system.route_planner
        start, goal, region = (-512, -1), (-508, -1), (-1, -1)
        middle = (-510, -1)
        with road_batches(system, fields, verify=True) as stats:
            around = routes._local_path(start, goal, region, {start, middle, goal, (-513, -1)})
            self.assertEqual((around[0], around[-1]), (start, goal))
            self.assertNotIn(middle, around)
            self.assertIn((-510, -2), around)
            self.assertIn(middle, routes._local_path(start, goal, region))
            # Identical bounds must not share base costs across planners.
            town._path(start, goal, (-512, -73, -436, -1), set(), {goal})
            routes._local_path((-5, -512), (-1, -512), region)
        first, second, street, last = client.roads.call_args_list
        self.assertEqual(first.args[:4], (77, 73, 72 * 77, 72 * 77 + 4))
        self.assertEqual(list(first.args[-1][-77:-72]), [8, 8, 0, 8, 8])
        self.assertEqual(second.args[-1][-75], 8)
        self.assertEqual(list(street.args[-1][-77:-72]), [10, 10, 10, 10, 0])
        self.assertEqual(last.args[:4], (77, 73, 72, 76))
        self.assertEqual((stats["grids"], stats["routes"], stats["verified"]), (3, 3, 4))
