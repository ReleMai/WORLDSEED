import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from tools.blood_terrain.generation import BatchedGenerator, MeasuredHydrology
from tools.blood_terrain.worker import LIBRARY, _sample, terrain_worker, validate_grid
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator


class TerrainGridTests(unittest.TestCase):
    def test_legacy_or_unknown_versions_never_reach_the_worker(self):
        pipe = Mock()
        for version in (7, 10):
            with self.assertRaises(ValueError):
                _sample(pipe, SimpleNamespace(version=version), 0, 0, 1, 1, 1)
        pipe.send_bytes.assert_not_called()

    def test_sampling_limits_before_native_call(self):
        limit = 1_000_000_000
        validate_grid(-limit, limit, 1, 1, 1)
        validate_grid(0, 0, 256, 256, 16)
        for index, invalid in enumerate((
            (-limit - 1, limit + 1), (-limit - 1, limit + 1),
            (-1, 0, 257), (-1, 0, 257), (-1, 0, 2, 15, 17),
        )):
            for value in invalid:
                args = [0, 0, 1, 1, 1]
                args[index] = value
                with self.subTest(grid=args), self.assertRaises(ValueError):
                    validate_grid(*args)


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodTerrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_land_climate_and_world_fields_match_at_boundaries(self):
        # Cross feature cells, wind regions and the negative latitude belt wrap.
        cases = (
            (9, b"worldseed", 0, 0, 1),
            (9, b"worldseed", -6144, -8192, 16),
            (9, b"worldseed", -512, -8192, 16),
            (9, b"worldseed", -3072, 6144, 1),
            (9, b"worldseed", -4096, 4096, 16),
            (9, b"worldseed", -999999984, 999999984, 1),
            (8, b"v8-climate-weather", -4096, -32768, 16),
        )
        provinces, winds = set(), set()
        lift = shadow = 0
        with terrain_worker() as sample:
            for version, seed, cx, cy, step in cases:
                ref = WorldGenerator(seed, self.registry, version=version)
                actual = WorldGenerator(seed, self.registry, version=version)
                x0, y0 = cx - 4 * step, cy - 3 * step
                grid = sample(actual, x0, y0, 9, 7, step)
                for y in range(y0, cy + 4 * step, step):
                    for x in range(x0, cx + 5 * step, step):
                        pos = WorldPos(x, y, 0)
                        land, climate = grid.land(x, y), grid.climate(x, y)
                        self.assertEqual(land, ref.landform_at(pos), pos)
                        self.assertEqual(climate, ref.climate_at(pos), pos)
                        self.assertEqual(grid.fields(x, y), ref.sample_fields(pos), pos)
                        provinces.add(land.province)
                        winds.add(climate.prevailing_wind_dx)
                        lift = max(lift, climate.orographic_lift)
                        shadow = max(shadow, climate.rain_shadow)
        self.assertEqual(len(provinces), 7)
        self.assertLess(min(winds), 0)
        self.assertGreater(max(winds), 0)
        self.assertGreater(min(lift, shadow), 2000)

    def test_overlapping_batches_agree_in_both_orders(self):
        fine = (-112, -112, 33, 33, 1)
        coarse = (-128, -128, 5, 5, 16)
        with terrain_worker() as sample:
            grids = []
            for order in ((fine, coarse), (coarse, fine)):
                gen = WorldGenerator(b"worldseed", self.registry, version=9)
                grids.extend(sample(gen, *args) for args in order)
            for y in (-112, -96, -80):
                for x in (-112, -96, -80):
                    values = [(g.land(x, y), g.climate(x, y), g.fields(x, y)) for g in grids]
                    self.assertEqual(values, [values[0]] * len(grids), (x, y))

    def test_maximum_grid_and_upwind_halo(self):
        ref = WorldGenerator(b"blood-maximum", self.registry, version=9)
        with terrain_worker() as sample:
            # Begin just before a lattice edge to require all 45x45 climate nodes.
            grid = sample(ref, -1, -1, 256, 256, 16)
            for x, y in ((-1, -1), (4079, -1), (2047, 2047), (-1, 4079), (4079, 4079)):
                self.assertEqual(grid.fields(x, y), ref.sample_fields(WorldPos(x, y)))
                self.assertEqual(grid.climate(x, y), ref.climate_at(WorldPos(x, y)))
            with self.assertRaises(IndexError):
                grid.land(0, 0)

    def test_hydrology_and_surface_materialization_share_the_same_fields(self):
        ref = WorldGenerator(b"worldseed", self.registry, version=9)
        original = HydrologyGenerator(ref)
        expected = original.prepare_window(0, 0, 0, 0, persist=False)
        ref.attach_hydrology(original)
        with terrain_worker() as sample:
            gen = BatchedGenerator(b"worldseed", self.registry, 9, sample)
            plan = MeasuredHydrology(gen)
            self.assertEqual(expected, plan.prepare_window(0, 0, 0, 0, persist=False))
            gen.attach_hydrology(plan)
            gen.prepare(-2, -2, 36, 36, 1)
            self.assertEqual(gen.generate_chunk(ChunkKey(0, 0)), ref.generate_chunk(ChunkKey(0, 0)))
            self.assertEqual(gen.cells, 80 * 80 + 36 * 36)
