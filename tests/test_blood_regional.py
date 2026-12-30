import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from tools.blood_terrain.generation import BatchedGenerator
from tools.blood_terrain.regional import regional_batches
from tools.blood_terrain.worker import LIBRARY, STRIDE, TerrainClient, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.world.generator import WorldGenerator
from worldseed.world.region_blocks import RegionBlockPlanner
from worldseed.world.world import World


class SparseRequestTests(unittest.TestCase):
    def test_invalid_requests_never_reach_the_worker(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for version, points in (
            (7, ((0, 0),)), (10, ((0, 0),)),
            (9, ()), (8, ((0, 0),) * 2049),
            (9, ((-1, 0), (4095, 0))), (8, ((0, 0), (0, -4096))),
            (9, ((0, 10**9 + 1),)), (8, ((-10**9 - 1, 0),)),
        ):
            with self.subTest(version=version, count=len(points), first=points[:1]):
                with self.assertRaises(ValueError):
                    client.sparse(SimpleNamespace(version=version), points)
        pipe.send_bytes.assert_not_called()


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodRegionalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_sparse_samples_match_python_in_both_orders(self):
        points = ((-97, -8193), (95, -8192), (-96, -8160), (0, -6144),
                  (-1, -8191), (-97, -8193), (3998, -4098))
        with terrain_worker() as sample:
            for version, seed in ((8, b"benchmark-seed"), (9, b"worldseed")):
                gen = WorldGenerator(seed, self.registry, version=version)
                grid = sample.sparse(gen, points)
                reverse = sample.sparse(gen, points[::-1])
                for i, (x, y) in enumerate(points):
                    pos = WorldPos(x, y)
                    with self.subTest(version=version, pos=pos):
                        self.assertEqual(grid.land(x, y), gen.landform_at(pos))
                        self.assertEqual(grid.climate(x, y), gen.climate_at(pos))
                        self.assertEqual(grid.fields(x, y), gen.sample_fields(pos))
                        # Check every slot, including both copies of the repeated point.
                        a, b = i * STRIDE, (len(points) - 1 - i) * STRIDE
                        self.assertEqual(grid.values[a:a + STRIDE], reverse.values[b:b + STRIDE])
                self.assertFalse(grid.contains(0, -8192))
                with self.assertRaises(IndexError):
                    grid.fields(0, -8192)

    def test_regional_plan_matches_python_and_restores_previous_grid(self):
        def prepared_world(gen):
            world = World(gen, self.registry, None)
            gen.hydrology.prepare_window(0, 0, 0, 0, persist=False)
            world.prepare_coastal_mouths((0, 0, 511, 511))
            return world

        seed = b"worldseed"
        control = prepared_world(WorldGenerator(seed, self.registry, version=9))
        expected = RegionBlockPlanner(control).plan(0, 0, persist=False)
        with terrain_worker() as sample:
            gen = BatchedGenerator(seed, self.registry, 9, sample)
            world = prepared_world(gen)
            gen.prepare(-2, -2, 5, 5, 1)
            original = gen.grid
            with regional_batches(gen, verify=True) as stats:
                actual = RegionBlockPlanner(world).plan(0, 0, persist=False)
            self.assertGreater(stats["points"], 0)
            self.assertIs(gen.grid, original)
            self.assertEqual(actual, expected)
