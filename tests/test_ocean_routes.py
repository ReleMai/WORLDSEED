"""Sea navigation shares the strategic planner and the Blood integer grid search."""
from array import array
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

from tools.blood_terrain.seaways import seaway_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos, split_world
from worldseed.systems.ocean_routes import chart_path
from worldseed.systems.ports import SHIP, sail
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.state import (
    LivingWorldState, RouteInfrastructureState, SettlementState, StructureInstance, pos_key,
)
from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.regional_plan import RoadSegmentPlan
from worldseed.world.world import World


def town(uid, x, y):
    return SettlementState(uid, uid, x // 512, y // 512, x, y, 70, "", "", "")


class SeaChartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Real v9 market seed, two coastal regional anchors and an inland settlement.
        registry = ContentRegistry.load(DATA_DIR)
        gen = WorldGenerator(b"worldseed-market-0", registry, version=9)
        cls.world = World(gen, registry, SimpleNamespace(load_chunk_deltas=lambda key: {}))
        gen.hydrology.load_or_generate(-2, 0)

    def setUp(self):
        self.state = LivingWorldState()
        for t in (town("east", -1108, 633), town("west", -1969, 314), town("inland", -1611, 778)):
            self.state.settlements[t.uid] = t
        self.routes = RoutePlanner(self.world, self.state, None)

    def test_real_ocean_only_order_independent_no_unprepared_generation(self):
        self.state.settlements["unprepared"] = town("unprepared", -1010, 532)
        before = self.state.to_dict()
        gen = self.world.generator
        with patch.object(gen.hydrology, "generate", side_effect=AssertionError("solved drainage")), \
             patch.object(gen, "generate_chunk", side_effect=AssertionError("generated a chunk")):
            lanes = self.routes.ocean_lanes()
            self.assertEqual(self.state.to_dict(), before)
            self.assertEqual([(p.origin, p.destination) for p in lanes], [("east", "west"), ("west", "east")])
            outbound, inbound = lanes
            self.assertEqual(outbound.uid, inbound.uid)
            self.assertEqual(outbound.cells, inbound.cells[::-1])
            self.assertEqual(len(outbound.cells), len(set(outbound.cells)))
            self.assertGreater(len(outbound.cells), 1000)
            self.assertTrue(self.routes.ocean_open(outbound))
            for a, b in zip(outbound.cells, outbound.cells[1:]):
                self.assertEqual(abs(a[0] - b[0]) + abs(a[1] - b[1]), 1)
            for x, y in outbound.cells:
                self.assertTrue(gen.terrain_at(WorldPos(x, y, 0)).startswith(("core:ocean_", "core:estuary_")))
            self.state.settlements = dict(reversed(list(self.state.settlements.items())))
            self.assertEqual(RoutePlanner(self.world, self.state, None).ocean_lanes(), lanes)
            with patch.object(gen, "landform_at", side_effect=AssertionError("reprobed warmed chart")):
                self.assertEqual(self.routes.ocean_lane("west", "east"), inbound)
                self.assertEqual(self.routes.ocean_lanes(), lanes)

    def test_temporary_closures_do_not_regenerate_geometry(self):
        lane = self.routes.ocean_lane("east", "west")
        x, y = lane.cells[200]
        self.state.structures[pos_key(x, y, 0)] = StructureInstance("core:port_deck", x, y, 0)
        self.assertFalse(self.routes.ocean_open(lane))
        self.state.structures.clear()
        p = WorldPos(x, y, 0)
        key, lx, ly = split_world(p)
        with patch.object(self.world, "revision", 2), patch.object(
            self.world.delta_source, "load_chunk_deltas", lambda k: {(lx, ly): "core:sand"} if k == key else {}
        ):
            self.assertFalse(self.routes.ocean_open(lane))
            with patch.object(self.world, "revision", 4), patch.dict(
                self.world.dirty_tiles, {p: "core:ocean_shallow"}
            ):
                self.assertTrue(self.routes.ocean_open(lane))
        with patch.object(self.world, "revision", 3), patch.dict(self.world.dirty_tiles, {p: "core:sand"}):
            self.assertFalse(self.routes.ocean_open(lane))
        street = RoadSegmentPlan("street", route_id="causeway", polyline=[(-1108, 633)])
        plans = SimpleNamespace(read_prepared=lambda uid: SimpleNamespace(roads=[street]) if uid == "east" else None)
        self.routes.ocean.settlement_planner = plans
        self.assertTrue(self.routes.ocean_open(lane))
        street.blocked = True
        self.assertFalse(self.routes.ocean_open(lane))
        street.blocked = False
        road = RouteInfrastructureState("causeway", condition=0)
        self.state.route_infrastructure[road.route_id] = road
        self.assertFalse(self.routes.ocean_open(lane))
        road.condition = 80
        self.assertTrue(self.routes.ocean_open(lane))
        self.assertEqual(self.routes.ocean_lane("east", "west"), lane)

    def test_player_skiff_on_and_off_lane_without_terrain_revision(self):
        lane = self.routes.ocean_lane("east", "west")
        self.assertTrue(self.routes.ocean_open(lane))
        on = WorldPos(*lane.cells[400], 0)
        off = next(p for p in (on.moved(0, 1), on.moved(1, 0), on.moved(0, -1), on.moved(-1, 0))
                   if (p.x, p.y) not in lane.cells and self.world.generator.terrain_at(p).startswith("core:ocean_"))
        structures = self.state.structures
        structures[pos_key(off.x, off.y, 0)] = StructureInstance(SHIP, off.x, off.y, 0)
        sim = SimpleNamespace(
            state=self.state,
            building=SimpleNamespace(structure_at=lambda p: structures.get(pos_key(p.x, p.y, p.z)),
                                     container_at=lambda p: None),
            settlement_physicalization=SimpleNamespace(crossing_at=lambda p: None, shell_at=lambda p: None),
            homestead=SimpleNamespace(at=lambda p: None),
        )
        self.assertTrue(sail(sim, off, on))
        self.assertFalse(self.routes.ocean_open(lane))
        self.assertTrue(sail(sim, on, off))
        self.assertTrue(self.routes.ocean_open(lane))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood DLL required")
    def test_native_real_route_ties_and_disconnection(self):
        sim = SimpleNamespace(route_planner=self.routes)
        expected = RoutePlanner(self.world, self.state, None).ocean_lanes()
        with terrain_worker(require_full=True) as client, seaway_batches(sim, client, verify=True) as stats:
            self.assertEqual(self.routes.ocean_lanes(), expected)
            self.assertGreater(stats["nodes"], 1000)
            self.assertGreater(stats["tiles"], 1000)
            solve = self.routes.ocean.solve
            self.assertEqual(solve(2, 2, 0, 3, array("i", [8, 8, 8, 8])), [0, 1, 3])
            self.assertEqual(solve(2, 2, 1, 2, array("i", [0, 8, 8, 0])), [])
            self.assertEqual(stats["batches"], stats["verified"])
            self.assertEqual(stats["fallback"] + stats["errors"], 0)
        self.assertIs(self.routes.ocean.solve, chart_path)

    def test_bad_worker_cannot_cross_land_or_wrap_rows(self):
        sim = SimpleNamespace(route_planner=self.routes)
        worker = SimpleNamespace(roads=lambda *args: ([1, 2], 1))
        with seaway_batches(sim, worker) as stats:
            for _ in range(2):
                self.assertEqual(self.routes.ocean.solve(2, 2, 1, 2, array("i", [0, 8, 8, 0])), [])
            self.assertEqual((stats["fallback"], stats["errors"]), (2, 1))

    def test_bad_sparse_sample_fails_verification_and_falls_back_in_play(self):
        sim = SimpleNamespace(route_planner=self.routes)
        cells = [(-1233, 400)]
        reference = self.routes.ocean.elevations(cells)
        worker = SimpleNamespace(sparse=lambda *args: SimpleNamespace(
            land=lambda x, y: SimpleNamespace(elevation=reference[0] + 1), dll_ns=1))
        with seaway_batches(sim, worker, verify=True), self.assertRaisesRegex(AssertionError, "terrain mismatch"):
            self.routes.ocean.elevations(cells)
        worker.sparse = lambda *args: SimpleNamespace(land=lambda x, y: SimpleNamespace(elevation=-1))
        with seaway_batches(sim, worker) as stats:
            self.assertEqual(self.routes.ocean.elevations(cells), reference)
            self.assertEqual(stats["errors"], 1)
            self.assertEqual(stats["fallback"], 1)


class CoastalBarrierTests(unittest.TestCase):
    def routes(self, barrier, xs=(480, 720)):
        # Dry barrier at x=600 never coincides with the 16-cell chart lattice.
        def height(x, y):
            return 26000 if y > 192 or (x == 600 and y >= barrier) else 18000

        domain = SimpleNamespace(
            elevation=[height(x * 16, y * 16) for y in range(64) for x in range(64)],
            global_index=lambda x, y: y * 64 + x,
        )
        hydro = SimpleNamespace(domain_for_world=HydrologyGenerator.domain_for_world,
                                cached_domain=lambda i, j: domain if (i, j) == (0, 0) else None)
        gen = SimpleNamespace(version=9, coast_morphology_version=0, world_seed=b"shoals", hydrology=hydro,
                              landform_at=lambda p: SimpleNamespace(elevation=height(p.x, p.y)))
        state = LivingWorldState()
        state.settlements = {str(x): town(str(x), x, 200) for x in xs}
        return RoutePlanner(SimpleNamespace(generator=gen, delta_source=None), state, None)

    def test_subgrid_headland_recharts_or_rejects_disconnected_coasts(self):
        self.assertFalse(self.routes(0).ocean_lanes())
        lanes = self.routes(175).ocean_lanes()
        self.assertEqual(len(lanes), 2)
        self.assertTrue(any(y < 175 for x, y in lanes[0].cells if x == 600))
        self.assertFalse(any(x == 600 and y >= 175 for x, y in lanes[0].cells))

    def test_legacy_terrain_and_missing_domains_remain_untouched(self):
        routes = self.routes(200)
        gen = routes.world.generator
        gen.version = 7
        self.assertFalse(routes.ocean_lanes())
        gen.version = 9
        cached = gen.hydrology.cached_domain
        gen.hydrology.cached_domain = lambda *args: None
        self.assertFalse(routes.ocean_lanes())
        gen.hydrology.cached_domain = cached
        self.assertEqual(len(routes.ocean_lanes()), 2)

    def test_daily_work_is_bounded_and_away_vessels_can_return(self):
        planner = self.routes(200, range(32, 992, 32))
        first = planner.ocean_lanes()
        self.assertGreater(len(first), 0)
        self.assertLessEqual(len(first), 8 * 2 * 2)
        planner.state.clock_minute += 1440
        self.assertNotEqual(first, planner.ocean_lanes())
        for lane in first:
            self.assertEqual(planner.ocean_lane(lane.destination, lane.origin).cells, lane.cells[::-1])
