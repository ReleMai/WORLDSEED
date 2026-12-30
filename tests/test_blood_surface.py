from array import array
from dataclasses import replace
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from tools.blood_terrain.generation import BatchedGenerator
from tools.blood_terrain.surface import COVER, _tables, surface_batches
from tools.blood_terrain.worker import LIBRARY, STRIDE, TerrainClient, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.world.generator import WorldFields, WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator


NATIVE = sys.platform == "win32" and LIBRARY.is_file()


class BloodSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_malformed_buffers_never_reach_worker(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        for data, fields, water in ((84, 21504, 1), (4097, 21504, 1), (85, 21503, 1),
                                    (85, 21504, 0), (85, 21504, 127), (85, 21504, 129),
                                    (85, 21504, 2373)):
            with self.subTest(lengths=(data, fields, water)), self.assertRaises(ValueError):
                client.surface(array("q", [0]) * data, array("i", [0]) * fields, array("i", [0]) * water)
        for count in (127, 133, 3264 + 7):
            with self.subTest(detailed_words=count), self.assertRaises(ValueError):
                client.surface(array("q", [0]) * 85, array("i", [0]) * 21504,
                               array("i", [0]) * count, detailed=True)
        pipe.send_bytes.assert_not_called()

    def test_temporary_grid_and_adapter_restored_after_worker_failure(self):
        sample = Mock(side_effect=RuntimeError("bad grid"))
        gen = BatchedGenerator(b"worldseed", self.registry, 9, sample)
        original = gen.generate_chunk
        with self.assertRaisesRegex(RuntimeError, "bad grid"), surface_batches(gen):
            gen.generate_chunk(ChunkKey(0, 0))
        self.assertIsNone(gen.grid)
        self.assertEqual(gen.generate_chunk, original)

    def test_unsupported_generators_keep_the_original_projection(self):
        key = ChunkKey(-1, 0)
        for version in (8, 10):
            with self.subTest(version=version):
                submit = Mock()
                gen = BatchedGenerator(b"worldseed", self.registry, version, submit)
                expected = WorldGenerator(b"worldseed", self.registry, version=version).generate_chunk(key)
                original = gen.generate_chunk
                with surface_batches(gen) as stats:
                    self.assertEqual(gen.generate_chunk(key), expected)
                self.assertEqual(stats["chunks"], 0)
                self.assertEqual(gen.generate_chunk, original)
                self.assertEqual(submit.mock_calls, [])

    @unittest.skipUnless(NATIVE, "optional Blood terrain DLL unavailable")
    def test_all_projection_codes_match_python_over_mixed_fields(self):
        # Mix fields deliberately to exercise shelves, saturation, lakes and
        # all five dry classes even when a particular real seed lacks them.
        gen = WorldGenerator(b"worldseed", self.registry, version=9)
        hydro = HydrologyGenerator(gen)
        coarse = gen.coast_v8.sample(WorldPos(0, 0))
        distances = (-321, -5, -65, -257, 8, 20, 21, 320, 80, 96, 256, 128, 21, 96, 32, 64)
        fields = [WorldFields(i * 5791 % 65536, i * 2791 % 65536, i * 9973 % 65536, i * 89 % 65536)
                  for i in range(1024)]
        terrain = array("i", [0]) * (1024 * STRIDE)
        for i, f in enumerate(fields):
            j = i * STRIDE
            terrain[j + 7], terrain[j + 9] = f.elevation, f.temperature
            terrain[j + 10], terrain[j + 20] = f.moisture, f.fertility
        observed = set()
        with terrain_worker() as sample:
            for n, (x, y) in enumerate(((-32, -96), (0, 0), (-512, 768), (4096, -2048), (-10**9, 10**9))):
                points = [WorldPos(x + i % 32, y + i // 32) for i in range(1024)]
                gen.sample_fields = dict(zip(points, fields)).__getitem__
                nodes = (WorldPos(x + dx, y + dy) for dy in range(0, 32, 8) for dx in range(0, 32, 8))
                coast = {p: replace(coarse, ocean=d < 0, coast_distance=-1 - d if d < 0 else d)
                         for p, d in zip(nodes, distances)}
                gen.coast_v8.sample = lambda p, **kw: coast[p]
                data = _tables(gen, x, y)
                fp = [(i * 11 + n * 18) % 60 for i in range(64)]
                depth = [(i * 997 + n * 89) % 3750 for i in range(64)]
                domain = SimpleNamespace(
                    lattice_spacing=16, global_index=lambda a, b: (b - y // 16 + 2) * 8 + a - x // 16 + 2,
                    river_class=[0] * 64, flow_to=[-1] * 64, watershed_id=[0] * 64,
                    floodplain_strength=fp, elevation=[0] * 64, filled_elevation=depth)
                hydro.cached_domain = lambda *args: domain
                water = array("i", (v for pair in zip(fp, depth) for v in pair))
                for packed in (array("i", [0]), water):
                    codes, _ = sample.surface(data, terrain, packed)
                    observed.update(codes)
                    for i, (p, f) in enumerate(zip(points, fields)):
                        if f.elevation < 23800:
                            tid = gen._phase5_coast_terrain(p, f)
                        elif f.elevation < 26500 or distances[i // 256 * 4 + i % 32 // 8] <= 20:
                            self.assertEqual(codes[i], 0)
                            continue
                        else:
                            tid = gen.surface_v9.sample(p.x, p.y, f).terrain_id
                            if packed is water:
                                tid = hydro.drainage_surface_at(p, prepared_only=True).terrain_override or tid
                        self.assertEqual("core:" + COVER[codes[i]], tid, p)
        self.assertEqual(observed, set(range(len(COVER))))

    @unittest.skipUnless(NATIVE, "optional Blood terrain DLL unavailable")
    def test_ocean_and_shoreline_match_python_in_shuffled_order(self):
        seed = b"benchmark-seed"
        keys = (ChunkKey(-1, -1), ChunkKey(0, 0), ChunkKey(1, 0), ChunkKey(4, -1))
        ref = WorldGenerator(seed, self.registry, version=9)
        expected = {key: ref.generate_chunk(key) for key in keys}
        with terrain_worker() as sample:
            gen = BatchedGenerator(seed, self.registry, 9, sample)
            original = gen.generate_chunk
            with surface_batches(gen) as stats:
                for i in (2, 0, 3, 1, 2):
                    key = keys[i]
                    gen.prepare(key.x * 32 - 2, key.y * 32 - 2, 36, 36, 1)
                    with self.subTest(key=key):
                        self.assertEqual(gen.generate_chunk(key), expected[key])
            self.assertEqual(stats["chunks"], 5)
            self.assertEqual(stats["drained_chunks"], 0)
            self.assertGreater(stats["native"], 0)
            self.assertGreater(stats["fallback"], 0)
            self.assertEqual(gen.generate_chunk, original)

    @unittest.skipUnless(NATIVE, "optional Blood terrain DLL unavailable")
    def test_detailed_projection_resolves_oxbows_and_banks_with_fewer_delegated_cells(self):
        seed = b"worldseed"
        ref = WorldGenerator(seed, self.registry, version=9)
        hydro = HydrologyGenerator(ref)
        domains = hydro.prepare_window(-1, 0, 0, 0, persist=False)
        ref.attach_hydrology(hydro)
        keys = (ChunkKey(-19, 0), ChunkKey(1, 1), ChunkKey(22, 7), ChunkKey(-32, 24))
        expected = [ref.generate_chunk(key) for key in keys]
        self.assertTrue(hydro.surface_at(WorldPos(-588, 19), prepared_only=True).oxbow_lake)
        self.assertEqual(ref.terrain_at(WorldPos(-595, 19)), "core:riverbank")
        with terrain_worker() as client:
            gen = BatchedGenerator(seed, self.registry, 9, client)
            plan = HydrologyGenerator(gen)
            for domain in domains:
                plan._remember(domain)
            gen.attach_hydrology(plan)
            with surface_batches(gen) as control:
                self.assertEqual([gen.generate_chunk(key) for key in keys], expected)
            with surface_batches(gen, detailed=True) as detailed:
                self.assertEqual([gen.generate_chunk(key) for key in keys], expected)
            self.assertEqual(detailed["drained_chunks"], len(keys))
            self.assertGreater(detailed["fallback"], 0)
            self.assertLess(detailed["fallback"], control["fallback"])

    @unittest.skipUnless(NATIVE, "optional Blood terrain DLL unavailable")
    def test_joint_drainage_matches_python_across_negative_domain_seam(self):
        def prepare(gen):
            plan = HydrologyGenerator(gen)
            domains = plan.prepare_window(-1, 0, 0, 0, persist=False)
            gen.attach_hydrology(plan)
            for domain in domains:
                gen.coastal_mouths.plans(domain)

        seed = b"worldseed"
        ref = WorldGenerator(seed, self.registry, version=9)
        prepare(ref)
        keys = (ChunkKey(-1, 0), ChunkKey(0, 0))
        expected = {key: ref.generate_chunk(key) for key in keys}
        with terrain_worker() as sample:
            gen = BatchedGenerator(seed, self.registry, 9, sample)
            prepare(gen)
            gen.prepare(-34, -2, 68, 36, 1)
            grid = gen.grid
            with surface_batches(gen, verify=True) as stats:
                for key in reversed(keys):
                    self.assertEqual(gen.generate_chunk(key), expected[key])
            self.assertEqual(stats["drained_chunks"], 2)
            self.assertGreater(stats["native"], 0)
            self.assertIs(gen.grid, grid)
