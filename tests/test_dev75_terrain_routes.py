"""Local route geometry is reusable. Damage, closures and crossings stay dynamic."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from worldseed.systems.route_planner import RegionalRoutePlan, RoutePlanner, TERRAIN_PATH_LIMIT
from worldseed.systems.state import LivingWorldState
from worldseed.world.hydrology import HydrologyDomain, HydrologyGenerator


class TerrainRouteTests(TestCase):
    def setUp(self):
        self.gen = gen = SimpleNamespace(world_seed=b"terrain-routes", version=8, coast_morphology_version=2,
                                         coastal_mouths=SimpleNamespace(_indexes={}))
        self.hydro = gen.hydrology = HydrologyGenerator(gen)
        self.domain = HydrologyDomain(0, 0, 2, 16, 64, 8, -8, -8, 80, 80, (), (), (), (), (), (), (), (), "prepared")
        self.prepare(self.domain)
        self.ridge = False
        self.world = SimpleNamespace(generator=gen, delta_source=None, environment_at=self.environment)
        self.planner = RoutePlanner(self.world, LivingWorldState(), None, version=4)
        self.uid = "core:road"
        self.plan = RegionalRoutePlan(self.uid, 4, "A", "B", [(-1, 0), (0, 0), (1, 0)],
                                      portals=[dict(to_cell=[0, 32]), dict(from_cell=[12, 32])],
                                      crossings=[dict(uid="bridge", x=6, y=32, kind="bridge")])
        self.planner._active_plans[self.uid] = self.plan

    def prepare(self, domain):
        self.hydro._remember(domain)
        self.gen.coastal_mouths._indexes[(0, 0, domain.fingerprint)] = ((), {})

    def environment(self, pos):
        slope = 100 if self.ridge and (pos.x, pos.y) == (4, 32) else 0
        return SimpleNamespace(open_water=pos.x == 6, flood_risk=0, slope=slope, wetness=0)

    def materialize(self):
        roads, crossings = self.planner.materialize_region((0, 0), {})
        return roads[0], crossings[0]

    def test_reuse_keeps_live_condition_closure_and_repair(self):
        p = self.planner
        # Isolate the local corridor. The regional planner has no detour here.
        with patch.object(p, "_reroute_route", return_value=False), patch.object(
                p, "_local_path", wraps=p._local_path) as search:
            first, bridge = self.materialize()
            self.assertEqual(bridge.condition, 100)
            initial = list(first.polyline)
            first.polyline.clear()
            p.damage_route(self.uid, 6, crossing_id="bridge")
            road, bridge = self.materialize()
            self.assertEqual(road.polyline, initial)
            self.assertEqual(bridge.condition, 94)
            self.assertEqual(search.call_count, 1)
            p.close_crossing_temporarily(self.uid, "bridge", p.state.clock_minute + 60, "storm")
            detour, bridge = self.materialize()
            self.assertNotIn((6, 32), detour.polyline)
            self.assertTrue(bridge.blocked)
            self.assertEqual(search.call_count, 2)
            p.repair_route(self.uid, 6, p.state.clock_minute + 1, crossing_id="bridge")
            repaired, bridge = self.materialize()
            self.assertEqual(initial, repaired.polyline)
            self.assertEqual(bridge.condition, 100)
            self.assertFalse(bridge.blocked)
            self.assertEqual(search.call_count, 2)
            p._material_cache.clear()
            p._terrain_paths.clear()
            self.assertEqual((repaired, bridge), self.materialize())
            self.assertEqual(search.call_count, 3)

    def test_projection_and_obstacles_match_uncached_search(self):
        p = self.planner
        original = self.materialize()[0]
        self.ridge = True
        self.prepare(replace(self.domain, fingerprint="changed"))
        changed = self.materialize()[0]
        self.assertNotEqual(original.polyline, changed.polyline)
        self.assertNotEqual(original.uid, changed.uid)
        for avoid in (set(), {(5, 32)}, {(5, 32), (5, 33)}):
            args = ((0, 32), (12, 32), (0, 0), avoid)
            fresh = p._local_path(*args)
            key = p._terrain_projection((0, 0))
            self.assertEqual(p._terrain_path(*args, key), fresh)
            self.assertEqual(p._terrain_path(*args, key), fresh)
        self.hydro.morphology_version += 1
        self.assertNotEqual(key, p._terrain_projection((0, 0)))
        self.gen.coast_morphology_version = 1
        self.assertNotEqual(key, p._terrain_projection((0, 0)))
        self.plan.portals[1]["from_cell"] = [12, 35]
        self.assertEqual(self.materialize()[0].polyline[-1], (12, 35))

    def test_no_terrain_memo_on_unprepared_hydrology_or_coast(self):
        p = self.planner
        self.gen.coastal_mouths._indexes.clear()
        self.materialize()
        self.assertFalse(p._terrain_paths)
        self.hydro._domain_cache.clear()
        with patch.object(self.hydro, "generate", side_effect=AssertionError):
            self.assertIsNone(p._terrain_projection((0, 0)))
            p._material_cache.clear()
            self.materialize()
        self.assertFalse(p._terrain_paths)
        self.prepare(self.domain)
        self.materialize()
        self.assertEqual(len(p._terrain_paths), 1)

    def test_cache_is_bounded_and_per_planner(self):
        p = self.planner
        key = p._terrain_projection((0, 0))
        for y in range(TERRAIN_PATH_LIMIT + 5):
            p._terrain_path((1, y), (2, y), (0, 0), set(), key)
        self.assertEqual(len(p._terrain_paths), TERRAIN_PATH_LIMIT)
        self.assertFalse(RoutePlanner(self.world, p.state, None, version=4)._terrain_paths)
