from array import array
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain.extraction import extraction_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.systems.resources import FeatureView, ResourceSystem
from worldseed.systems.state import LivingWorldState, NPCState, pos_key
from worldseed.world.generator import WorldGenerator
from worldseed.world.world import World


def _farm():
    field = Row(uid="f", kind="farm", crop_id="crop", purpose="field",
                cells=[(-2, -4), (1, -4), (0, -4), (-2, -4), (1, -3), (-1, -3), (-2, -3)])
    pen = Row(uid="p", kind="farm", purpose="pen", cells=[(0, -3)])
    skeleton = Row(parcels=[field, pen], pieces=[
        Row(x=-2, y=-4, piece_id="gate", role="pen_gate"),
        Row(x=0, y=-4, piece_id="wall"), Row(x=0, y=-3, piece_id="wall"),
        Row(x=-2, y=-3, piece_id="missing"), Row(x=-6, y=-3, piece_id="wall")],
        roads=[Row(polyline=[(1, -3), (1000, 300)])])
    definitions = Row(settlement_pieces={"gate": Row(passable=True), "wall": Row(passable=False)})
    system = SettlementProfessionSystem(LivingWorldState(), definitions, b"seed", None,
                                       Row(skeleton_for=lambda uid: skeleton), None, None, None)
    return Row(professions=system), skeleton


def _logger():
    reads = []
    origin = WorldPos(-33, -1)
    def tree(pos, minute, reader):
        reads.append(pos)
        if pos.y == -1 and pos.x in (-35, -30):
            return FeatureView("oak")
        return None
    world = Row(surface_reader=lambda: lambda pos: Row(terrain=Row(passable=True)))
    registry = Row(resources={"oak": Row(tags=("tree",), yields={"log": (2, 4)})}, items={})
    physical = Row(destination_for=lambda *args: origin, passable=lambda pos, base: base)
    state = LivingWorldState()
    state.activity_reservations["a"] = Row(activity="woodcutting", actor_uid="other", status="reserved",
                                           expires_minute=60, x=-35, y=-1)
    planner = SettlementProfessionSystem(state, registry, b"seed", world, physical, None, None, Row(tree_at=tree))
    actor = NPCState("worker", "Test", 30, "lumberjack", [], -33, -1, 0, "home", "guild")
    return Row(professions=planner), actor, reads


class ExtractionAdapterTests(unittest.TestCase):
    def test_negative_plot_indices_exclude_roads_gates_and_duplicates(self):
        sim, skeleton = _farm()
        system = sim.professions
        client = Mock()
        client.simulation.return_value = (array("i", [3, 3, 4, 5, 0, 0, 0, 0]), 7)
        with extraction_batches(sim, client, verify=True) as stats:
            self.assertEqual(system._field_cells(Row(uid="town"), "crop"), [(1, -4), (-2, -3), (-1, -3)])
            self.assertEqual(system._field_cells(Row(uid="town"), "other"), [])
            outliers = [(-1, 0), (65536, 0)]
            self.assertEqual(system._harvest_cells(skeleton, outliers), outliers)
        name, params, rows, words = client.simulation.call_args.args
        self.assertEqual((name, list(params), words), ("ws_extraction_v1", [1, 8, 7], 8))
        self.assertEqual(list(rows), [0, 3, 2, 0, 7, 5, 4, 0, 2, 6, 7])
        self.assertEqual((stats["batches"], stats["verified"], stats["fallback"]), (1, 1, 1))

    def test_ring_order_matches_original_and_uses_only_the_current_claims(self):
        sim, _, _ = _logger()
        planner = sim.professions
        origin = WorldPos(-33, -1)
        claimed = {(-31, -1), (-30, -1)}
        client = Mock()
        client.simulation.return_value = (array("i", [2, 6, 8, 10, -1, 16, 18, 22]), 5)
        expected = list(planner._tree_rings(origin, 2, claimed))
        with extraction_batches(sim, client, verify=True) as stats:
            self.assertEqual(list(planner._tree_rings(origin, 2, claimed)), expected)
        self.assertEqual(list(client.simulation.call_args.args[2]), [-1, 14])
        self.assertEqual((stats["verified"], stats["searches"], stats["dll_ns"]), (1, 1, 5))

    def test_worker_failure_before_first_tree_does_not_replay_world_reads(self):
        baseline, actor, expected_reads = _logger()
        expected = baseline.professions._tree_target(actor, None, 60)
        for failure in (TimeoutError("lost"), (array("i", [0]), 5)):
            sim, actor, reads = _logger()
            planner = sim.professions
            original = planner._tree_target, planner._tree_rings, planner._prepare_logging_access
            client = Mock()
            client.simulation.side_effect = [failure]
            with extraction_batches(sim, client) as stats:
                self.assertEqual(planner._tree_target(actor, None, 60), expected)
                self.assertEqual(reads, expected_reads)
                self.assertNotIn(WorldPos(-35, -1), reads)
                self.assertEqual(planner._tree_target(actor, None, 61)[4], WorldPos(-35, -1))
            self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))
            self.assertEqual((planner._tree_target, planner._tree_rings, planner._prepare_logging_access), original)
            client.simulation.assert_called_once()
            client.pipe.close.assert_called_once()

    def test_verification_rejects_reordered_offsets_before_terrain_reads(self):
        sim, actor, reads = _logger()
        client = Mock()
        client.simulation.side_effect = lambda name, params, rows, n: (array("i", [0]) * n, 1)
        with self.assertRaisesRegex(AssertionError, "search order"), extraction_batches(sim, client, verify=True):
            sim.professions._tree_target(actor, None, 0)
        self.assertEqual(reads, [])


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class NativeExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_maximum_rings_and_harvest_exclusions(self):
        sim, skeleton = _farm()
        system = sim.professions
        with extraction_batches(sim, self.client, verify=True) as stats:
            rings = list(system._tree_rings(WorldPos(-300, 17), 60, {(-360, 17), (-298, 17)}))
            self.assertEqual(sum(len(offsets) for _, offsets in rings), 7314)
            self.assertEqual(system._field_cells(Row(uid="town")), [(1, -4), (-2, -3), (-1, -3)])
            skeleton.roads[0].polyline.append((-2, -3))
            self.assertEqual(system._field_cells(Row(uid="town")), [(1, -4), (-1, -3)])
        self.assertEqual(stats["verified"], 3)

    def test_sparse_search_and_access_preserve_exact_tree_reads_and_chunk_order(self):
        def run(native, verify=False):
            sim, actor, _ = _logger()
            planner = sim.professions
            gen = WorldGenerator(b"woodland", self.registry, version=9)
            keys, reads = [], []
            def load(key):
                keys.append(key)
                return {}
            world = World(gen, self.registry, Row(load_chunk_deltas=load), auto_hydrology=False)
            resources = ResourceSystem(planner.state, self.registry, b"woodland", world, version=5)
            planner.resources, planner.world, planner.registry = resources, world, self.registry
            planner.state.soils[pos_key(-31, -1, 0)] = object()
            tree = resources.tree_at
            def record(pos, minute, reader):
                reads.append(pos)
                return tree(pos, minute, reader)
            resources.tree_at = record
            def search():
                found = planner._tree_target(actor, None, 60)
                self.assertEqual(len(world.cache), 0)
                planner._prepare_logging_access(WorldPos(-33, -1))
                planner._prepare_logging_access(WorldPos(-33, -1))
                return found, reads, keys, world.cache.peek(ChunkKey(-2, -1))
            if not native:
                return search()
            original = gen.generate_chunk
            with extraction_batches(sim, self.client, verify=verify) as stats:
                # market_trace installs its observer after the live adapters.
                with patch.object(gen, "generate_chunk", wraps=gen.generate_chunk) as observer:
                    result = search()
                    observer.assert_called_once_with(ChunkKey(-2, -1))
            self.assertEqual(gen.generate_chunk, original)
            self.assertEqual((stats["chunks"], stats["grids"], stats["verified"]), (1, 1, int(verify)))
            self.assertGreater(stats["sparse_reads"], 0)
            self.assertFalse(hasattr(gen, "grid"))
            self.assertFalse(hasattr(gen, "sample_batch"))
            return result
        expected = run(False)
        self.assertEqual(expected, run(True))
        self.assertEqual(expected, run(True, verify=True))
