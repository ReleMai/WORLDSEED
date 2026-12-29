"""Sparse lumberjack reads must select the same harvestable trees as gameplay."""
import unittest
from copy import copy
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from worldseed.config import CHUNK_SIZE, DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.ai import NPCSystem
from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.systems.resources import FeatureView, ResourceSystem
from worldseed.systems.state import LivingWorldState, NPCState, pos_key
from worldseed.world.chunk import Chunk
from worldseed.world.world import World


class ForestryPlanningTests(unittest.TestCase):
    seed = b"forestry"

    @classmethod
    def setUpClass(cls):
        cls.content = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.registry = copy(self.content)
        self.registry.resources = self.content.resources.copy()
        self.state = LivingWorldState()
        self.terrain = {}
        fields = SimpleNamespace(moisture=52000, temperature=29000, fertility=53000)
        generator = SimpleNamespace(
            version=4, sample_fields=lambda pos: fields,
            terrain_at=lambda pos: self.terrain.get(pos, "core:forest"),
            generate_chunk=Mock(side_effect=AssertionError("planning generated a terrain chunk")),
        )
        source = SimpleNamespace(load_chunk_deltas=lambda key: {})
        self.world = World(generator, self.registry, source)

    def test_cold_queries_match_full_placement_across_versions_and_chunk_edges(self):
        self.terrain.update({WorldPos(-1, 0): "core:cave_mouth", WorldPos(1, 0): "core:water"})
        reader = self.world.surface_reader()
        reference = SimpleNamespace(tile_at=reader, generator=self.world.generator, delta_source=None)
        for version in range(1, 6):
            with self.subTest(version=version):
                normal = ResourceSystem(self.state, self.registry, self.seed, reference, version)
                sparse = ResourceSystem(self.state, self.registry, self.seed, self.world, version)
                trees = 0
                for y in range(-8, 8):
                    for x in range(-8, 8):
                        pos = WorldPos(x, y)
                        fv = normal.feature_at(pos, 0)
                        expected = fv if fv and "tree" in self.registry.resources[fv.feature_id].tags else None
                        self.assertEqual(sparse.tree_at(pos, 0, reader), expected, pos)
                        trees += expected is not None
                self.assertGreater(trees, 0)

    def test_cold_gate_skips_terrain_but_never_overrides_prepared_placements(self):
        pos = next(WorldPos(x, 0) for x in range(2, CHUNK_SIZE)
                   if hash_u64(self.seed, "resource3-struct-gate", 5, x, 0) % 1000 >= 155)
        forbidden = Mock(side_effect=AssertionError("unnecessary terrain lookup"))
        sparse = ResourceSystem(self.state, self.registry, self.seed, self.world, 5)
        self.assertIsNone(sparse.tree_at(pos, 0, forbidden))

        tree = replace(self.registry.resources["core:oak_tree"], id="test:tree")
        self.registry.resources[tree.id] = tree
        cells = [None] * (CHUNK_SIZE ** 2)
        cells[1], cells[pos.x] = "core:reed_bed", tree.id
        self.world.delta_source.load_generated_resource_chunk = lambda *args: cells
        prepared = ResourceSystem(self.state, self.registry, self.seed, self.world, 5)
        self.assertIsNone(prepared.tree_at(WorldPos(0, 0), 0, forbidden))
        self.assertIsNone(prepared.tree_at(WorldPos(1, 0), 0, forbidden))
        self.state.resource_depletion[pos_key(pos.x, pos.y, 0)] = 0
        for day, stage in ((0, "stump"), (50, "sapling"), (240, "mature")):
            self.assertEqual(prepared.tree_at(pos, day * 1440, self.world.surface_reader()),
                             FeatureView(tree.id, stage))
        self.terrain[pos] = "core:cave_mouth"
        self.assertIsNone(prepared.tree_at(pos, 0, self.world.surface_reader()))

    def test_target_and_work_position_use_sparse_cells_and_live_blockers(self):
        cells = [None] * (CHUNK_SIZE ** 2)
        for x in (2, 3, 4, 5, 6, 8):
            cells[x] = "core:oak_tree"
        self.world.delta_source.load_generated_resource_chunk = lambda *args: cells
        resources = ResourceSystem(self.state, self.registry, self.seed, self.world, 5)
        self.state.resource_depletion[pos_key(2, 0, 0)] = 0
        self.state.soils[pos_key(3, 0, 0)] = object()
        self.state.activity_reservations["other"] = SimpleNamespace(
            activity="woodcutting", actor_uid="other", status="reserved", x=4, y=0, expires_minute=60)
        self.terrain[WorldPos(6, -1)] = "core:water"
        physical = SimpleNamespace(
            destination_for=lambda *args: WorldPos(0, 0),
            clears_natural_feature=lambda pos: pos == WorldPos(5, 0),
            passable=lambda pos, base: base and pos != WorldPos(5, 0),
        )
        resources.attach_settlement_physicalization(physical)
        planner = SettlementProfessionSystem(self.state, self.registry, self.seed, self.world,
                                             physical, None, None, resources)
        npc = NPCState("worker", "Test", 30, "lumberjack", [], 0, 0, 0, "home", "guild")
        result = planner._tree_target(npc, None, 60)
        self.assertEqual(result[4:6], (WorldPos(6, 0), WorldPos(7, 0)))
        self.world.generator.generate_chunk.assert_not_called()

    def test_unsuccessful_search_keeps_only_camp_apron_walkable_and_honors_locks(self):
        camp = WorldPos(-1, 10)
        npc = NPCState("worker", "Test", 30, "lumberjack", [], 5, 10, 0, "home", "guild")
        npc.workplace_id = "camp"
        ai = NPCSystem(self.state, self.seed, None, self.world)
        ai.settlement_physicalization = SimpleNamespace(
            destination_for=lambda *args: camp, cell_at=lambda pos: None)
        ai.resources = ResourceSystem(self.state, self.registry, self.seed, self.world, 5)
        self.world.delta_source.load_generated_resource_chunk = lambda *args: [None] * (CHUNK_SIZE ** 2)
        def ground(key):
            chunk = Chunk.empty(key)
            for i in range(len(chunk.terrain)):
                chunk.terrain[i] = self.registry.terrain_index("core:grass")
            return chunk
        self.world.generator.generate_chunk.side_effect = ground
        planner = SettlementProfessionSystem(self.state, self.registry, self.seed, self.world,
                                             ai.settlement_physicalization, None, None, ai.resources)
        planner._output_storage = Mock(return_value=object())
        self.assertEqual(planner._logging_plan(npc, None, 0, None), [])
        ai._wait_for_work(npc, None)
        self.assertEqual((npc.tasks[0]["x"], npc.tasks[0]["y"]), (0, 10))
        ai.property_security = SimpleNamespace(blocks_actor=lambda p, actor, minute: p.x >= 0)
        ai._wait_for_work(npc, None)
        self.assertEqual((npc.tasks[0]["x"], npc.tasks[0]["y"]), (-1, 9))
        self.assertTrue(ai.movement_passable(npc, camp, 0))
        self.assertTrue(ai.movement_passable(npc, camp.moved(0, -1), 0))
        self.assertEqual(len(self.world.cache), 2)

    def test_committed_trip_prepares_only_camp_to_tree_rectangle(self):
        planner = SettlementProfessionSystem(self.state, self.registry, self.seed, self.world,
                                             None, None, None, None)
        self.world.tile_at = Mock()
        planner._prepare_logging_access(WorldPos(-1, 1), WorldPos(32, -1), WorldPos(31, -1))
        self.assertCountEqual([call.args[0] for call in self.world.tile_at.call_args_list],
                              [WorldPos(x, y) for y in (-32, 0) for x in (-32, 0, 32)])
