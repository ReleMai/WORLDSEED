"""Check whole settlement plans as well as the two native placement queries."""
from __future__ import annotations

from collections import Counter
from contextlib import nullcontext
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.audit_settlement_layouts import ARCHETYPES, POPULATIONS, synthetic_fixture
from tools.blood_terrain.buildings import building_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR, SETTLEMENT_PLAN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


class BuildingAdapterTests(unittest.TestCase):
    def test_append_only_roads_and_detached_working_sets(self):
        world = SimpleNamespace(generator=SimpleNamespace(world_seed=b"roads"), delta_source=None)
        planner = SettlementSkeletonPlanner(world)
        original = planner._road_cell_set
        roads = [SimpleNamespace(polyline=[(0, 0), (1, 0)])]

        def generate(plan, rows):
            first = planner._road_cell_set(rows)
            first.add((22, 44))  # tentative edits are private to this building
            rows.append(SimpleNamespace(polyline=[(1, 0), (1, 1)]))
            self.assertEqual(planner._road_cell_set(rows), original(rows))
            self.assertEqual(planner._road_cell_set([]), set())
            raise RuntimeError("placement interrupted")

        with patch.object(planner, "_generate_buildings", generate):
            with building_batches(planner, Mock(), verify=True) as stats:
                with self.assertRaisesRegex(RuntimeError, "placement interrupted"):
                    planner._generate_buildings(None, roads)
                self.assertEqual(planner._road_cell_set, original)
                self.assertEqual(stats["road_reads"], 2)
            self.assertIs(planner._generate_buildings, generate)


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BuildingPlanTests(unittest.TestCase):
    def test_full_plans_across_resource_profiles_and_population_ranks(self):
        registry = ContentRegistry.load(DATA_DIR)
        totals = Counter()
        functions = Counter()

        def build(profile, size, client=None):
            world, region, uid = synthetic_fixture(registry, profile, size, version=SETTLEMENT_PLAN_VERSION)
            planner = SettlementSkeletonPlanner(world)
            batch = building_batches(planner, client, verify=True) if client else nullcontext()
            with batch as stats:
                skeleton = planner.plan(region, uid, size, persist=False)
            if stats:
                totals.update(stats)
                functions.update((s.function, s.enclosed) for s in skeleton.structures)
            return skeleton.to_dict()

        with terrain_worker() as client:
            for profile in ARCHETYPES:
                for size in POPULATIONS:
                    with self.subTest(profile=profile, size=size):
                        expected = build(profile, size)
                        actual = build(profile, size, client)
                        for key, value in expected.items():
                            self.assertEqual(value, actual[key], f"{profile}/{size} {key}")
                        self.assertEqual(expected.keys(), actual.keys())
        self.assertEqual(totals["fallback"], 0)
        self.assertGreater(totals["paths"], 0)
        self.assertEqual(totals["paths"], totals["verified_paths"])
        self.assertGreater(totals["targets"], 0)
        self.assertEqual(totals["worksites"], totals["verified_sites"])
        for function in ("mine_site", "logging_camp"):
            self.assertGreater(functions[function, True], 0)
            self.assertEqual(functions[function, False], 0)
        self.assertGreater(functions["animal_pen", False], 0)
