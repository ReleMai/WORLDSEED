from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.generation import BatchedGenerator
from tools.blood_terrain.resources import resource_batches
from tools.blood_terrain.worker import LIBRARY, SparseGrid, TerrainClient, terrain_worker
from worldseed.config import CHUNK_SIZE, DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.clock import SEASONS
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.state import LivingWorldState
from worldseed.world.generator import WorldGenerator
from worldseed.world.world import World


class ResourceProtocolTests(unittest.TestCase):
    def test_modded_tables_outside_mask_and_integer_limits_keep_python_builder(self):
        gen = SimpleNamespace(version=9, grid=SimpleNamespace(step=1, contains=lambda x, y: True),
                              batch_ns=0, generate_chunk=Mock(), sample_batch=Mock())
        system = ResourceSystem(LivingWorldState(), SimpleNamespace(resources={}), b"worldseed",
                                SimpleNamespace(generator=gen), version=5)
        feature = SimpleNamespace(seasons=(), blocks_movement=False, tags=(), min_temp=0,
                                  max_temp=2**40, min_moisture=0, max_moisture=65535)
        original = system._build_feature_chunk = Mock(return_value=("original",))
        for count in (1, 64):
            system.by_terrain = {"core:grass": [feature] * count}
            with self.subTest(count=count), resource_batches(system) as stats:
                self.assertEqual(system._build_feature_chunk(0, 0, "spring"), ("original",))
                self.assertEqual(stats["cells"], 0)
        self.assertEqual(original.call_count, 2)
        gen.sample_batch.resources.assert_not_called()

    def test_incomplete_coverage_or_full_scratch_preserves_original_builder(self):
        original = Mock(return_value=("original",))
        grid = SparseGrid(0, 0, 32, 32, 1, memoryview(b""), 0, {(0, 0): 0, (31, 31): 21})
        gen = SimpleNamespace(version=9, grid=grid, batch_ns=0, generate_chunk=Mock(), sample_batch=Mock())
        system = SimpleNamespace(version=5, world=SimpleNamespace(generator=gen), _build_feature_chunk=original,
                                 _structural_cache={}, by_terrain={})
        with resource_batches(system) as stats:
            self.assertEqual(system._build_feature_chunk(0, 0, "spring"), ("original",))
            gen.grid = SimpleNamespace(step=1, contains=lambda x, y: True)
            system._structural_cache = range(131070)
            self.assertEqual(system._build_feature_chunk(0, 0, "spring"), ("original",))
        self.assertEqual(stats["cells"], 0)
        self.assertEqual(original.call_count, 2)
        gen.sample_batch.resources.assert_not_called()

    def test_invalid_resource_buffers_never_reach_worker(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for cells, definitions in ((8191, 4), (8193, 4), (8192, 3), (8192, 65537)):
            with self.subTest(cells=cells, definitions=definitions), self.assertRaises(ValueError):
                client.resources(array("i", [0]) * cells, array("i", [0]) * definitions)
        with self.assertRaises(ValueError):
            client.resources(array("i", [0]) * 8192, array("q", [0]) * 4)
        pipe.send_bytes.assert_not_called()


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodResourceTests(unittest.TestCase):
    seed = b"worldseed"

    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def _system(self, gen, version):
        # Isolate seasonal placement and spacing from drainage preparation.
        deltas = SimpleNamespace(load_chunk_deltas=lambda key: {})
        world = World(gen, self.registry, deltas, auto_hydrology=False)
        return ResourceSystem(LivingWorldState(), self.registry, self.seed, world, version=version)

    def test_seasonal_placement_matches_python_in_reverse_chunk_order(self):
        reference = self._system(WorldGenerator(self.seed, self.registry, version=9), 5)
        cases = [(cx, 0, season) for season in SEASONS for cx in (-1, 0)]
        expected = {case: reference._build_feature_chunk(*case) for case in cases}
        self.assertTrue(any(any(chunk) for chunk in expected.values()))
        with terrain_worker() as sample:
            gen = BatchedGenerator(self.seed, self.registry, 9, sample)
            system = self._system(gen, 5)
            original = system._build_feature_chunk
            with resource_batches(system) as stats:
                for cx, cy, season in reversed(cases):
                    gen.prepare(cx * CHUNK_SIZE - 2, cy * CHUNK_SIZE - 2, 36, 36, 1)
                    with self.subTest(cx=cx, season=season):
                        actual = system._build_feature_chunk(cx, cy, season)
                        self.assertEqual(actual, expected[cx, cy, season])
                self.assertEqual(stats["cells"], len(cases) * CHUNK_SIZE ** 2)
            self.assertEqual(system._build_feature_chunk, original)

    def test_legacy_resource_version_keeps_python_placement_on_prepared_grid(self):
        reference = self._system(WorldGenerator(self.seed, self.registry, version=9), 4)
        expected = reference._build_feature_chunk(0, 0, "spring")
        with terrain_worker() as sample:
            gen = BatchedGenerator(self.seed, self.registry, 9, sample)
            gen.prepare(-2, -2, 36, 36, 1)
            system = self._system(gen, 4)
            with resource_batches(system) as stats:
                self.assertEqual(system._build_feature_chunk(0, 0, "spring"), expected)
                self.assertEqual(stats["cells"], 0)
