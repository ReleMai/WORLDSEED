from array import array
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.spawn import find_spawn
from tools.blood_terrain.worker import LIBRARY, TerrainClient, terrain_worker
from worldseed.app import _find_spawn
from worldseed.core.coords import WorldPos


def _fixture(client):
    grass = SimpleNamespace(terrain_id="core:grass", terrain=SimpleNamespace(passable=True, tags=()))
    water = SimpleNamespace(terrain_id="core:water", terrain=SimpleNamespace(passable=False, tags=("water",)))
    tree = SimpleNamespace(tags=("tree",), terrains=(), min_temp=0, max_temp=65535,
                           min_moisture=0, max_moisture=65535, required_tool_tag="axe",
                           blocks_movement=True, yields={})
    supplies = SimpleNamespace(tags=(), required_tool_tag=None, blocks_movement=False,
                               yields={"core:stone", "core:brush", "core:stout_branch", "core:fruit"})
    registry = SimpleNamespace(terrains={"core:grass": grass.terrain},
                               resources={"tree": tree, "supplies": supplies},
                               items={"core:fruit": SimpleNamespace(nutrition=1)})
    generator = SimpleNamespace(version=9, sample_batch=client, terrain_at=lambda p: "core:grass",
                                sample_fields=lambda p: SimpleNamespace(temperature=32000, moisture=30000))
    world = SimpleNamespace(generator=generator, registry=registry, is_passable=lambda p: p.y != 14,
                            tile_at=lambda p: water if p.y == 14 else grass)
    features = {0: SimpleNamespace(stage="mature", feature_id="supplies"),
                28: SimpleNamespace(stage="mature", feature_id="tree")}
    resources = SimpleNamespace(registry=registry, blocks_movement=lambda p: p.y == 28,
                                feature_at=lambda p: features.get(p.y))
    return world, resources


class SpawnProtocolTests(unittest.TestCase):
    def test_bad_inputs_do_not_reach_worker(self):
        pipe = Mock()
        client = TerrainClient(pipe)
        bad = [array("i", [0]) * n for n in (843, 845)] + [array("q", [0]) * 844]
        for i, value in ((0, -1000000001), (1, 1000000001), (2, 2), (3, -1), (843, 128)):
            cells = array("i", [0]) * 844
            cells[i] = value
            bad.append(cells)
        for cells in bad:
            with self.assertRaises(ValueError):
                client.spawn(cells)
        pipe.send_bytes.assert_not_called()

    def test_other_origins_versions_and_missing_resources_use_python(self):
        world, resources = _fixture(Mock())
        with patch("tools.blood_terrain.spawn._original", return_value=WorldPos(1, 2)) as original:
            for origin, version, system in (("village", 9, resources), ("wilderness", 7, resources),
                                            ("wilderness", 8, None)):
                world.generator.version = version
                stats = {}
                self.assertEqual(find_spawn(world, origin, system, stats), WorldPos(1, 2))
                original.assert_called_with(world, origin, system)
                self.assertEqual(stats["candidates"], 0)
        world.generator.sample_batch.spawn.assert_not_called()

    def test_verification_detects_wrong_reach_before_selection(self):
        client = Mock()
        client.spawn.return_value = ((62, 811, 976), 7)
        world, resources = _fixture(client)
        with patch("tools.blood_terrain.spawn.land_sites", return_value=[(0, 0, 0, 0)]):
            with self.assertRaisesRegex(AssertionError, "Spawn audit mismatch"):
                find_spawn(world, "wilderness", resources, {}, verify=True)

    def test_verification_rechecks_opportunities_independently_of_packed_bits(self):
        client = Mock()
        client.spawn.return_value = ((60, 812, 932), 7)
        world, resources = _fixture(client)
        dry = array("i", [0, 0, 1]) + array("i", [61]) * 812 + array("i", [60]) * 29
        with (patch("tools.blood_terrain.spawn.land_sites", return_value=[(0, 0, 0, 0)]),
              patch("tools.blood_terrain.spawn._cells", return_value=dry)):
            with self.assertRaisesRegex(AssertionError, "Spawn audit mismatch"):
                find_spawn(world, "wilderness", resources, {}, verify=True)

    def test_threshold_requires_450_and_accepts_distant_tree(self):
        client = Mock()
        client.spawn.side_effect = [((62, 449, 614), 3), ((62, 450, 605), 7)]
        world, resources = _fixture(client)
        stats = {}
        with patch("tools.blood_terrain.spawn.land_sites", return_value=[(0, 0, 0, 0), (1, 80, 80, 0)]):
            self.assertEqual(find_spawn(world, "wilderness", resources, stats), WorldPos(80, 0))
        self.assertEqual(stats["viable"], 1)
        self.assertEqual(stats["dll_ns"], 10)


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class BloodSpawnTests(unittest.TestCase):
    def test_independent_world_generators_select_the_same_real_site(self):
        from tools.blood_terrain.generation import BatchedGenerator
        from tools.blood_terrain.surface import surface_batches
        from worldseed.config import DATA_DIR
        from worldseed.content.registry import ContentRegistry
        from worldseed.systems.resources import ResourceSystem
        from worldseed.systems.state import LivingWorldState
        from worldseed.world.generator import WorldGenerator
        from worldseed.world.world import World

        seed = b"spawn-parity"
        registry = ContentRegistry.load(DATA_DIR)

        def starting_world(gen):
            deltas = SimpleNamespace(load_chunk_deltas=lambda key: {})
            world = World(gen, registry, deltas, auto_hydrology=False)
            return world, ResourceSystem(LivingWorldState(), registry, seed, world, version=5)

        world, resources = starting_world(WorldGenerator(seed, registry, version=9))
        expected = _find_spawn(world, "wilderness", resources)
        with terrain_worker() as client:
            gen = BatchedGenerator(seed, registry, 9, client)
            world, resources = starting_world(gen)
            stats = {}
            with surface_batches(gen) as batches:
                actual = find_spawn(world, "wilderness", resources, stats, verify=True)
        self.assertEqual(actual, expected)
        self.assertGreater(stats["candidates"], 0)
        self.assertGreater(batches["chunks"], 0)
        self.assertIsNone(gen.grid)

    def test_native_audits_match_python_and_stop_on_fifth_viable_site(self):
        sites = [(i, abs(x), x, 0) for i, x in enumerate((-80, 80, 160, 240, 320, 0))]
        with terrain_worker() as client:
            world, resources = _fixture(client)
            with patch("worldseed.world.start_sites.land_sites", return_value=sites):
                expected = _find_spawn(world, "wilderness", resources)
            stats = {}
            with patch("tools.blood_terrain.spawn.land_sites", return_value=sites):
                actual = find_spawn(world, "wilderness", resources, stats, verify=True)
        self.assertEqual(actual, expected)
        self.assertEqual(actual, WorldPos(-80, 0))
        self.assertEqual(stats["candidates"], 5)
        self.assertEqual(stats["viable"], 5)
        self.assertEqual(stats["flags"], [62] * 5)
        self.assertEqual(stats["reachable"], [812] * 5)
        self.assertEqual(stats["scores"], [967, 967, 957, 947, 937])
