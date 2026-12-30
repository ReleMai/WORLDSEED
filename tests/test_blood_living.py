import sys
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from tools.blood_terrain.generation import BatchedGenerator
from tools.blood_terrain.living import PotentialSampler, living_batches
from tools.blood_terrain.worker import LIBRARY, MAX_WATER, _sample, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.world.hydrology import HydrologyGenerator


class LivingPotentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_bad_water_dimensions_do_not_reach_worker(self):
        pipe = Mock()
        gen = BatchedGenerator(b"worldseed", self.registry, 9, Mock())
        for width, count in ((64, 128), (128, 0), (128, 127), (128, 129), (128, MAX_WATER + 5)):
            with self.subTest(width=width, count=count), self.assertRaises(ValueError):
                _sample(pipe, gen, -32, -32, width, 128, 1, water=[0] * count)
        pipe.send_bytes.assert_not_called()

    def test_chunk_miss_restores_grid_and_propagates_worker_failure(self):
        submit = Mock(side_effect=TimeoutError("worker deadline"))
        gen = BatchedGenerator(b"worldseed", self.registry, 9, submit)
        previous = gen.grid = object()
        with self.assertRaisesRegex(TimeoutError, "worker deadline"):
            with living_batches(gen):
                gen.generate_chunk(ChunkKey(-1, 0))
        submit.assert_called_once_with(gen, -34, -2, 36, 36, 1)
        self.assertIs(gen.grid, previous)
        self.assertNotIn("generate_chunk", vars(gen))

    def test_unprepared_and_underground_reads_never_plan_or_submit(self):
        submit = Mock()
        gen = BatchedGenerator(b"worldseed", self.registry, 9, submit)
        sampler = PotentialSampler(gen)
        self.assertIsNone(sampler.at(WorldPos(0, 0)))
        plan = HydrologyGenerator(gen)
        gen.attach_hydrology(plan)
        for pos in (WorldPos(-1, -1), WorldPos(0, 0, -1), WorldPos(0, 0, 1)):
            self.assertIsNone(sampler.at(pos))
        self.assertIsNone(plan.cached_domain(-1, -1))
        self.assertIsNone(plan.cached_domain(0, 0))
        submit.assert_not_called()

    def test_unsupported_versions_keep_prepared_python_fields(self):
        for version in (7, 10):
            with self.subTest(version=version):
                submit = Mock()
                gen = BatchedGenerator(b"worldseed", self.registry, version, submit)
                plan = HydrologyGenerator(gen, version=1 if version == 7 else 2)
                plan.load_or_generate(0, 0)
                gen.attach_hydrology(plan)
                sampler = PotentialSampler(gen)
                pos = WorldPos(32, 48)
                actual = sampler.at(pos)
                self.assertIsNotNone(actual)
                self.assertEqual(actual, gen.environment_at(pos))
                submit.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_v8_lake_noise_boundaries_and_changed_drainage_fingerprint(self):
        with terrain_worker() as sample:
            gen = BatchedGenerator(b"worldseed", self.registry, 8, sample)
            plan = HydrologyGenerator(gen)
            base = plan.load_or_generate(0, 0)
            gen.attach_hydrology(plan)
            sampler = PotentialSampler(gen)
            pos = WorldPos(5, 5)
            # Damp land with no channels. Only the fill depth changes between reads.
            for depth, defer in ((1098, False), (1099, True), (1599, True), (1600, False)):
                domain = replace(base, fingerprint=str(depth), river_class=(0,) * len(base.elevation),
                                 filled_elevation=tuple(e + depth for e in base.elevation))
                with self.subTest(depth=depth), patch.object(plan, "cached_domain", return_value=domain):
                    prior = sampler.stats["fallback"]
                    result = sampler.at(pos)
                    self.assertEqual(result, gen.environment_at(pos))
                    self.assertEqual(sampler.stats["fallback"] - prior, int(defer))
                    if not defer:
                        self.assertEqual(result.open_water, depth == 1600)
            self.assertEqual(sampler.stats["blocks"], 4)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_joint_window_matches_python_across_blocks_and_defers_channels(self):
        with terrain_worker() as sample:
            gen = BatchedGenerator(b"worldseed", self.registry, 9, sample)
            plan = HydrologyGenerator(gen)
            domains = plan.prepare_window(-1, 0, 0, 0, persist=False)
            gen.attach_hydrology(plan)
            # Span signed block and drainage boundaries, including the domain seam.
            positions = [WorldPos(x, y) for x in (-65, -64, -1, 0, 15, 16, 63, 64)
                         for y in (0, 15, 16, 63, 64)]
            expected = {pos: gen.environment_at(pos) for pos in positions}
            self.assertNotIn(None, expected.values())
            blocks = {(p.x // 64, p.y // 64) for p in positions}
            for reverse in (False, True):
                sampler = PotentialSampler(gen, verify=reverse)
                order = reversed(positions) if reverse else positions
                native_pos = None
                for pos in order:
                    before = sampler.stats["native"]
                    self.assertEqual(sampler.at(pos), expected[pos], pos)
                    if sampler.stats["native"] > before:
                        native_pos = pos
                self.assertIsNotNone(native_pos)
                self.assertEqual(sampler.stats["blocks"], len(blocks))

            # A prepared mouth delegates to Python even with the block cached.
            prior = sampler.stats["fallback"]
            domain = plan.cached_domain(*plan.domain_for_world(native_pos.x, native_pos.y))
            with patch.object(gen.coastal_mouths, "at", return_value=("core:estuary_shallow", None, -1)) as mouth:
                self.assertEqual(sampler.at(native_pos), gen.environment_at(native_pos))
                mouth.assert_any_call(native_pos, domain, prepared_only=True)
            self.assertEqual(sampler.stats["fallback"], prior + 1)

            channel = next(WorldPos(*domain.world_xy(i)) for domain in domains
                           for i in domain.core_indices() if domain.river_class[i] and domain.flow_to[i] >= 0)
            sampler = PotentialSampler(gen)
            self.assertEqual(sampler.at(channel), gen.environment_at(channel))
            self.assertEqual(sampler.stats["fallback"], 1)
            self.assertEqual(sampler.stats["native"], 0)
