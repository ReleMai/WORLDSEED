"""Walking reuses geometry and prepared wilderness without reusing live state."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from tests.test_homestead_safety import prepared_engine
from worldseed.config import CHUNK_SIZE, DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.sim.engine import Simulation
from worldseed.systems.lod import LODSystem
from worldseed.systems.state import LivingWorldState, pos_key
from worldseed.world.environmental_fields import EnvironmentalFieldSampler
from worldseed.world.generator import WorldGenerator


class WalkingSightTests(TestCase):
    def test_reused_geometry_is_exact_in_each_octant_and_ignores_absolute_coordinates(self):
        origin = WorldPos(-65, 511, -1)
        for dx in range(-16, 17):
            for dy in range(-16, 17):
                line = list(Simulation._bresenham(origin, origin.moved(dx, dy)))
                self.assertEqual(Simulation._sight_offsets(dx, dy),
                                 tuple((p.x-origin.x, p.y-origin.y) for p in line[1:-1]))

    def test_empty_cells_skip_shoreline_work_and_living_tree_visibility_is_current(self):
        sim, _ = prepared_engine(self)
        source, blocker, target = WorldPos(10, 10), WorldPos(11, 10), WorldPos(12, 10)
        resources = sim.resources
        season = resources._season()
        cells = [None] * CHUNK_SIZE ** 2
        resources._cache_feature_chunk((0, 0, season), tuple(cells))
        self.assertEqual(resources.resident_placement(blocker), (True, None))
        self.assertEqual(resources.resident_placement(WorldPos(-1, 10)), (False, None))
        with patch.object(resources, "_shoreline_reed", side_effect=AssertionError("unexpected sampling")):
            self.assertTrue(sim._visible_from(source, target, {}))
        cells[blocker.y * CHUNK_SIZE + blocker.x] = "core:oak_tree"
        resources._cache_feature_chunk((0, 0, season), tuple(cells))
        key = pos_key(blocker.x, blocker.y, 0)
        sim.state.resource_depletion.pop(key, None)
        self.assertFalse(sim._visible_from(source, target, {}))
        sim.state.resource_depletion[key] = sim.clock.minute
        self.assertTrue(sim._visible_from(source, target, {}))


class WildernessEdgeTests(TestCase):
    def setUp(self):
        self.state = LivingWorldState()
        self.state.realized_regions = sorted(f"{x},{y}" for x in (-1, 0, 1) for y in (-2, -1, 0))
        self.lod = LODSystem(self.state)
        self.origin = (0, -1)
        self.west = (-1, -1)
        self.pos = WorldPos(-1, -72)
        self.plan = SimpleNamespace(settlement_present=True, settlement_anchor=(-359, -270))
        self.planner = Mock()
        self.planner.read_prepared.return_value = self.planner.plan.return_value = self.plan

    def test_brief_edge_crossing_reuses_preparation_but_advances_local_ecology(self):
        sim, _ = prepared_engine(self)
        sim._nearby_region_key = self.origin
        sim.region_planner = self.planner
        with patch.object(sim.route_planner, "sync") as routes, \
             patch.object(sim.settlement_physicalization, "sync") as settlements, \
             patch.object(sim.ecology, "materialize_near") as ecology:
            sim._ensure_nearby_world(self.pos)
            routes.assert_not_called()
            settlements.assert_not_called()
            ecology.assert_called_once_with(self.pos, 0)
        self.planner.plan.assert_not_called()
        self.assertEqual(sim._nearby_region_key, self.origin)

    def test_saved_window_survives_reconstruction_without_promoting_the_destination(self):
        restored = LODSystem(LivingWorldState.from_dict(self.state.to_dict()))
        self.assertEqual(restored.activation_region(self.pos, None, self.planner), self.origin)
        self.planner.plan.assert_called_once_with(*self.west, persist=True)
        self.assertEqual(restored.activation_region(WorldPos(-65, -72), self.origin, self.planner), self.west)
        self.assertEqual(restored.state.realized_regions, self.state.realized_regions)
        self.assertFalse(restored.state.settlements)

    def test_nearby_towns_known_routes_and_margin_limit_keep_normal_activation(self):
        activate = self.lod.activation_region
        self.assertEqual(activate(WorldPos(-64, -72), self.origin, self.planner), self.origin)
        self.assertEqual(activate(WorldPos(-65, -72), self.origin, self.planner), self.west)
        self.plan.settlement_anchor = (-257, -72)
        self.assertEqual(activate(self.pos, self.origin, self.planner), self.west)
        self.plan.settlement_anchor = (-359, -270)
        self.state.route_infrastructure["route"] = object()
        self.assertEqual(activate(self.pos, self.origin, self.planner), self.west)
        self.state.route_infrastructure.clear()
        self.state.settlements["settlement:-1:-1"] = object()
        self.assertEqual(activate(self.pos, self.origin, self.planner), self.west)

    def test_ambiguous_windows_missing_plans_and_vertical_transitions_activate_normally(self):
        self.state.realized_regions.extend(f"-2,{y}" for y in (-2, -1, 0))
        self.assertEqual(self.lod.activation_region(self.pos, None, self.planner), self.west)
        self.planner.plan.assert_not_called()
        self.planner.read_prepared.return_value = None
        self.assertEqual(self.lod.activation_region(self.pos, self.origin, self.planner), self.west)
        self.planner.read_prepared.return_value = self.plan
        cave = WorldPos(self.pos.x, self.pos.y, -1)
        self.assertEqual(self.lod.activation_region(cave, self.origin, self.planner), self.west)


class WalkingFieldTests(TestCase):
    def test_slope_stencil_matches_full_sampling_for_legacy_and_geological_worlds(self):
        registry = ContentRegistry.load(DATA_DIR)
        for version in (3, 7, 8, 9):
            gen = WorldGenerator(b"edge-walk", registry, version=version)
            full = EnvironmentalFieldSampler(SimpleNamespace(sample_fields=gen._sample_fields))
            for pos in (WorldPos(-33, -1), WorldPos(0, 0), WorldPos(511, 512)):
                expected = full._derive(pos, None)
                self.assertEqual(gen.environmental_fields._derive(pos, None), expected)
                self.assertEqual(gen.sample_fields(pos), gen._sample_fields(pos))
            self.assertEqual(gen._cached_fields.cache_info().maxsize, 4096)
            self.assertGreaterEqual(gen._cached_fields.cache_info().hits, 3)
