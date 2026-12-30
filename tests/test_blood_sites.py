from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.generation import BatchedGenerator
from tools.blood_terrain.settlements import DetailedSiteSampler, SiteSampler
from tools.blood_terrain.worker import DURATION, LIBRARY, SITE_WATER, SITE_WORDS, TerrainClient, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.world import World


def _river_probes(domains):
    """Walk short transects around real channel nodes, inside the prepared window."""
    for domain in domains:
        for i in domain.core_indices():
            if not domain.river_class[i] or domain.flow_to[i] < 0:
                continue
            x, y = domain.world_xy(i)
            if x <= -1024 or y == 0:
                continue
            yield WorldPos(x, y)
            for d in range(1, 13):
                for dx, dy in ((d, 0), (-d, 0), (0, d), (0, -d)):
                    yield WorldPos(x + dx, y + dy)


class SiteSamplerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_incomplete_drainage_and_truncated_site_reply(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        gen = BatchedGenerator(b"worldseed", self.registry, 9, client)
        for width, count in ((128, None), (64, 128), (128, 127), (128, 133), (128, 134),
                             (128, SITE_WATER + 7)):
            water = None if count is None else [0] * count
            with self.subTest(width=width, count=count), self.assertRaises(ValueError):
                client(gen, -32, -32, width, 128, 1, water=water, sites=True)
        pipe.send_bytes.assert_not_called()
        pipe.poll.return_value = True
        pipe.recv_bytes.return_value = DURATION.pack(7) + bytes((SITE_WORDS - 1) * 4)
        with patch("tools.blood_terrain.worker.build_tables", return_value=array("q", [0]) * 112):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                client(gen, -32, -32, 128, 128, 1, water=[0] * 128, sites=True)
        self.assertEqual(pipe.send_bytes.call_args.args[0][:1], b"H")

    def test_unprepared_domains_do_not_trigger_planning_or_native_work(self):
        gen = BatchedGenerator(b"worldseed", self.registry, 9, Mock())
        plan = HydrologyGenerator(gen)
        gen.attach_hydrology(plan)
        sampler = SiteSampler(gen)
        cost = Mock()
        self.assertIsNone(sampler.at(WorldPos(-1, 0)))
        self.assertIsNone(sampler.at(WorldPos(0, 0, -1)))
        for route in (True, False):
            self.assertIsNone(sampler.road_grid((-1, 0, 0, 1), route, cost))
        self.assertIsNone(plan.cached_domain(-1, 0))
        self.assertIsNone(plan.cached_domain(0, 0))
        gen.sample_batch.assert_not_called()
        cost.assert_not_called()

    def test_detailed_sites_require_lake_lattice_and_complete_segments(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        gen = BatchedGenerator(b"worldseed", self.registry, 9, client)
        for count in (128, 145, 147, SITE_WATER + 18 + 7):
            with self.subTest(count=count), self.assertRaises(ValueError):
                client(gen, -32, -32, 128, 128, 1, water=[0] * count, sites=2)
        pipe.send_bytes.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_detailed_sites_resolve_previous_exceptions_and_both_cost_lanes(self):
        with terrain_worker() as client:
            gen = BatchedGenerator(b"worldseed", self.registry, 9, client)
            world = World(gen, self.registry, None, auto_hydrology=False)
            plan = HydrologyGenerator(gen)
            plan.prepare_window(-1, 0, 0, 0, persist=False)
            gen.attach_hydrology(plan)
            control = SiteSampler(gen)
            detailed = DetailedSiteSampler(gen, verify=True)
            town = SettlementSkeletonPlanner(world)
            routes = RoutePlanner(world, None, None)
            # Fixed v9 points in the same joint window. The scar has a dry
            # interior, and a filled depression takes precedence over channels.
            probes = (
                (-588, 19, 95), (-595, 19, 80), (-1005, 784, 80),
                (35, 35, 95), (720, 224, 100), (736, 240, 100),
            )
            for x, y, freshwater in probes:
                point = WorldPos(x, y)
                fields = detailed.at(point)
                self.assertEqual(fields, control.at(point))
                self.assertEqual(fields.resources.freshwater, freshwater)
                box = x - 2, y - 2, x + 2, y + 2
                for route, cost in ((False, lambda a, b: town._road_cost(a, b, frozenset())),
                                    (True, routes._local_cost)):
                    expected = [cost(a, b) or 0 for b in range(y - 2, y + 3) for a in range(x - 2, x + 3)]
                    fallback = Mock(side_effect=AssertionError("unexpected road cost fallback"))
                    self.assertEqual(list(detailed.road_grid(box, route, fallback)), expected)
            self.assertEqual(control.stats["fallback"], len(probes))
            self.assertEqual(detailed.stats["native"], len(probes))
            self.assertEqual(detailed.stats["fallback"], 0)

    def test_only_delegated_costs_use_python_in_world_coordinates(self):
        gen = BatchedGenerator(b"worldseed", self.registry, 9, Mock())
        gen.set_coast_morphology_version(0)
        sampler = SiteSampler(gen)
        block = array("i", [0]) * SITE_WORDS
        block[62 * 14 + 12] = 17
        block[62 * 14 + 13] = 23
        block[63 * 14 + 12] = block[63 * 14 + 13] = -1
        with patch.object(sampler, "_prepared", return_value=object()), \
                patch.object(sampler, "_block", return_value=memoryview(block)):
            for route, value, expected in ((False, None, [17, 0]), (True, 338, [23, 338])):
                cost = Mock(return_value=value)
                self.assertEqual(list(sampler.road_grid((-2, 0, -1, 0), route, cost)), expected)
                cost.assert_called_once_with(-1, 0)

    def test_coastal_override_uses_only_the_prepared_bucket_and_fingerprint(self):
        gen = BatchedGenerator(b"worldseed", self.registry, 9, Mock())
        sampler = SiteSampler(gen)
        domain = SimpleNamespace(domain_x=-1, domain_y=0, fingerprint="current")
        block = array("i", [0] * 12 + [10, 8]) * 4096
        buckets = {(-1, 0): ("mouth",)}
        index = {(-1, 0, "stale"): ((), buckets)}
        cost = Mock(return_value=138)
        bounds = (-33, 0, -31, 0)
        with (patch.object(sampler, "_prepared", return_value=domain),
              patch.object(sampler, "_block", return_value=memoryview(block)),
              patch.object(gen.coastal_mouths, "_indexes", index),
              patch.object(gen.coastal_mouths, "at", side_effect=[("override",), None]) as mouth):
            self.assertEqual(list(sampler.road_grid(bounds, True, cost)), [8, 8, 8])
            mouth.assert_not_called()
            index[-1, 0, "current"] = ((), buckets)
            self.assertEqual(list(sampler.road_grid(bounds, True, cost)), [8, 138, 8])
            cost.assert_called_once_with(-32, 0)
            self.assertTrue(all(c.kwargs["prepared_only"] for c in mouth.call_args_list))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_prepared_channels_banks_and_cost_grids_match_python_across_seams(self):
        with terrain_worker() as client:
            gen = BatchedGenerator(b"worldseed", self.registry, 9, client)
            world = World(gen, self.registry, None, auto_hydrology=False)
            plan = HydrologyGenerator(gen)
            domains = plan.prepare_window(-1, 0, 0, 0, persist=False)
            gen.attach_hydrology(plan)
            sampler = SiteSampler(gen, verify=True)
            town = SettlementSkeletonPlanner(world)
            routes = RoutePlanner(world, None, None)

            # Find examples in the real solved drainage, excluding uncertain
            # geometry so Python fallback cannot satisfy the channel checks.
            found = {}
            for p in _river_probes(domains):
                surface = plan.surface_at(p, prepared_only=True)
                if surface.river_class and gen.sample_fields(p).elevation >= 23800:
                    kind = "channel"
                elif surface.terrain_override == "core:riverbank":
                    kind = "bank"
                else:
                    continue
                if kind in found:
                    continue
                before = sampler.stats["native"]
                fields = sampler.at(p)
                if sampler.stats["native"] > before:
                    self.assertEqual(fields, world.environment_at(p))
                    found[kind] = p
                    if len(found) == 2:
                        break
            self.assertEqual(set(found), {"channel", "bank"})
            self.assertEqual(sampler.at(found["channel"]).resources.freshwater, 100)
            self.assertEqual(sampler.at(found["bank"]).flood_risk, 55)

            # Use the unpatched planners as independent controls for both lanes.
            bounds = [(-3, 62, 3, 66), (-65, 15, -62, 17), (62, 15, 65, 17)]
            bounds.extend((p.x - 1, p.y - 1, p.x + 1, p.y + 1) for p in found.values())
            for box in bounds:
                left, top, right, bottom = box
                points = [WorldPos(x, y) for y in range(top, bottom + 1) for x in range(left, right + 1)]
                for p in reversed(points):
                    self.assertEqual(sampler.at(p), world.environment_at(p), p)
                for route, cost in ((False, lambda x, y: town._road_cost(x, y, frozenset())),
                                    (True, routes._local_cost)):
                    with self.subTest(bounds=box, route=route):
                        expected = [cost(p.x, p.y) or 0 for p in points]
                        self.assertEqual(list(sampler.road_grid(box, route, cost)), expected)
