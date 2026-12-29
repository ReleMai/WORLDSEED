"""Sparse planning reads preserve projected terrain, edits and cache boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from worldseed.config import CHUNK_SIZE, DATA_DIR, WORLDGEN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos, split_world
from worldseed.persistence.database import WorldDatabase
from worldseed.world.generator import WorldGenerator
from worldseed.world.region_blocks import REGION_SIZE, RegionBlockPlanner, RegionWaterExit
from worldseed.world.world import World


class SurfaceReaderTests(unittest.TestCase):
    seed = b"sparse-surface"

    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = WorldDatabase.create(Path(folder.name) / "terrain.db", "Surface", self.seed.hex())
        self.addCleanup(self.db.close)

    def world(self, version):
        return World(WorldGenerator(self.seed, self.registry, version), self.registry, self.db)

    def test_cold_projection_matches_materialized_negative_cells_without_loading_chunks(self):
        cells = [WorldPos(-CHUNK_SIZE, -1), WorldPos(-6, -9), WorldPos(-1, -CHUNK_SIZE)]
        for version in (4, WORLDGEN_VERSION):
            with self.subTest(version=version):
                world = self.world(version)
                read = world.surface_reader()
                with patch.object(world.generator, "generate_chunk", side_effect=AssertionError):
                    sparse = [read(p) for p in cells]
                    with self.assertRaises(ValueError):
                        read(WorldPos(-1, -1, -1))
                self.assertEqual(len(world.cache), 0)
                self.assertEqual(sparse, [world.tile_at(p) for p in cells])

    def test_versioned_surface_cache_saved_delta_and_unsaved_pin_in_priority_order(self):
        self.db.set_meta("hydrology_morphology_version", 1)
        self.db.set_meta("coast_morphology_version", 1)
        pos = WorldPos(-2, -33)
        key, _, _ = split_world(pos)
        self.db.store_generated_surface_chunk(key, 8, 2, 1, 1, ["core:grass"] * CHUNK_SIZE**2)
        self.db.save_state(turn=1, player_id=1, position=pos, inventory={}, tile_deltas={pos: "core:water"})
        world = self.world(8)
        with (patch.object(world.generator, "terrain_at", side_effect=AssertionError),
              patch.object(self.db, "load_generated_surface_chunk", wraps=self.db.load_generated_surface_chunk) as load):
            read = world.surface_reader()
            self.assertEqual(read(pos).terrain_id, "core:water")
            self.assertEqual(read(pos.moved(1, 0)).terrain_id, "core:grass")
            load.assert_called_once_with(key, 8, 2, 1, 1)
            self.assertEqual(read(pos), world.tile_at(pos))
            world.set_terrain(pos, "core:forest")
            load.reset_mock()
            self.assertEqual(world.surface_reader()(pos), world.tile_at(pos))
            self.assertEqual(world.surface_reader()(pos).terrain_id, "core:forest")
            load.assert_not_called()
            self.assertEqual(world.dirty_tiles, {pos: "core:forest"})

    def test_legacy_chunk_lookups_are_reused_then_evicted_within_one_pass(self):
        world = self.world(4)
        pos = WorldPos(0, 0)
        key, _, _ = split_world(pos)
        self.db.store_generated_chunk(key, 4, ["core:grass"] * CHUNK_SIZE**2)
        with (patch.object(self.db, "load_generated_chunk", wraps=self.db.load_generated_chunk) as load,
              patch.object(self.db, "load_chunk_deltas", wraps=self.db.load_chunk_deltas) as deltas,
              patch.object(world.generator, "terrain_at", return_value="core:water") as project):
            read = world.surface_reader()
            for x in range(CHUNK_SIZE):
                self.assertEqual(read(WorldPos(x, 0)).terrain_id, "core:grass")
            load.assert_called_once_with(key, 4)
            deltas.assert_called_once_with(key)
            for x in range(1, 33):
                self.assertEqual(read(WorldPos(x * CHUNK_SIZE, 0)).terrain_id, "core:water")
            self.assertEqual(read(pos).terrain_id, "core:grass")
            self.assertEqual((load.call_count, deltas.call_count, project.call_count), (34, 34, 32))
            self.assertEqual(len(world.cache), 0)

    def test_dry_region_edges_skip_currents_but_keep_river_lake_and_ocean(self):
        world = self.world(WORLDGEN_VERSION)
        river, lake = WorldPos(32, 0), WorldPos(0, 64)
        sea = {WorldPos(REGION_SIZE - 1, y) for y in (32, 64, 96)}
        world.generator.hydrology.surface_at = lambda p, **kw: SimpleNamespace(
            lake=p == lake, river_class=2 if p == river else 0)
        world.generator.sample_fields = lambda p: SimpleNamespace(elevation=23799 if p in sea else 23800)
        world.current_at = Mock(return_value=SimpleNamespace(heading="west", speed=42))
        exits = RegionBlockPlanner(world)._water_edges(0, 0)
        self.assertCountEqual(exits, [
            RegionWaterExit("north", 32, 2, "west", 42, "river"),
            RegionWaterExit("west", 64, 3, "west", 42, "river"),
            RegionWaterExit("east", 32, 0, "west", 42, "ocean"),
        ])
        self.assertCountEqual([call.args[0] for call in world.current_at.call_args_list], sea | {river, lake})
        self.assertTrue(all(call.kwargs["prepared_only"] for call in world.current_at.call_args_list))

    def test_missing_watershed_read_once_per_plan_and_rechecked_after_failure(self):
        hydro = self.world(WORLDGEN_VERSION).generator.hydrology
        with patch.object(self.db, "load_generated_hydrology_domain", return_value=None) as load:
            with self.assertRaises(RuntimeError), hydro.regional_reads():
                for _ in range(100):
                    self.assertIsNone(hydro.cached_domain(-1, 2))
                load.assert_called_once_with(-1, 2, hydro.version)
                raise RuntimeError("abandoned plan")
            self.assertIsNone(hydro.cached_domain(-1, 2))
            self.assertEqual(load.call_count, 2)
