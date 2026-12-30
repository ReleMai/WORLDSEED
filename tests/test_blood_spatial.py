"""Local preparation must respect changes to doors, ownership, furniture and stairs."""
from array import array
from types import SimpleNamespace as Record
import sys
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain import forestry, outdoor, preparation, spatial, worker
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.systems import interior_furnishing as furnishing
from worldseed.systems.ai import NPCSystem
from worldseed.systems.building import BuildingSystem
from worldseed.systems.interior_state import InteriorRect
from worldseed.systems.interiors import InteriorSystem
from worldseed.systems.physicalization import PhysicalizedSettlementCell as Cell
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.state import LivingWorldState, pos_key
from worldseed.world.chunk import Chunk
from worldseed.world.world import World


def _street():
    state = LivingWorldState()
    terrains = {"dirt": Record(passable=True, tags=("soil",)),
                "cliff": Record(passable=False, tags=("rock",)),
                "swamp": Record(passable=True, tags=("wetland",))}
    tree = Record(id="tree", tags=("tree",), terrains=("dirt",), blocks_movement=True)
    ids = tuple(terrains)
    registry = Record(terrain_ids=ids, terrains=terrains, terrain=terrains.__getitem__,
                      terrain_id=ids.__getitem__, terrain_index=ids.index,
                      settlement_pieces={}, resources={"tree": tree},
                      structures={"wall": Record(passable=False, tags=())})
    world = World(Record(version=9), registry, Record(), auto_hydrology=False)
    world.cache.loader = Mock(side_effect=AssertionError("cannot generate during movement"))
    plan = SettlementPhysicalizationSystem(world, registry, None, None)
    building = BuildingSystem(state, registry)
    building.attach_settlement_physicalization(plan)
    security = PropertySecuritySystem(state, registry, b"test", plan, None,
                                      Record(actor_has_key=lambda uid, lock: False))
    resources = ResourceSystem(state, registry, b"test", world)
    resources.attach_settlement_physicalization(plan)
    actors = NPCSystem(state, b"test", None, world, building)
    actors.resources = resources
    actors.property_security = security
    actors.settlement_physicalization = plan
    for x in (-1, 0):
        ck = ChunkKey(x, 0, 0)
        world.cache.put(ck, Chunk.empty(ck))
        placed = [None] * 1024
        if x < 0:
            placed[31] = "tree"
        resources._cache_feature_chunk((x, 0, resources._season()), tuple(placed))
    return Record(world=world, state=state, npcs=actors, resources=resources, building=building,
                  property_security=security, settlement_physicalization=plan, player_pos=WorldPos(-1, 0))


class WalkBatchTests(unittest.TestCase):
    def test_incompatible_or_failed_layout_disables_grid_without_touching_world(self):
        for reply in (EOFError(), (array("i", [-1]) * 2048, 0), (array("i", [1]), 0)):
            sim, client = _street(), Mock()
            client.simulation.side_effect = [reply]
            original = sim.npcs._walk_cost
            order = tuple(sim.world.cache._chunks)
            with spatial.spatial_batches(sim, client) as stats:
                self.assertEqual(tuple(sim.world.cache._chunks), order)
                for x in (-1, 1, -1, 33):
                    args = Record(uid="walker"), WorldPos(x, 0), 0
                    self.assertEqual(sim.npcs._walk_cost(*args), original(*args))
                self.assertEqual((stats["errors"], stats["fallback"], stats["chunks"]), (1, 1, 0))
            self.assertEqual(client.simulation.call_count, 1)
            self.assertNotIn("_walk_cost", vars(sim.npcs))
            sim.world.cache.loader.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "local Blood build required")
    def test_native_paths_apply_every_cache_touch_in_order_across_live_corrections(self):
        start, goal = WorldPos(-8, 4), WorldPos(6, 4)
        walker = Record(uid="walker")

        def travel(sim):
            touches = []
            get = sim.world.cache.get
            placement = sim.resources._load_prepared_feature_chunk

            def terrain(key):
                touches.append(("terrain", key))
                return get(key)

            def overlay(x, y, season):
                touches.append(("resource", x, y, season))
                return placement(x, y, season)

            routes = []
            with (patch.object(sim.world.cache, "get", terrain),
                  patch.object(sim.resources, "_load_prepared_feature_chunk", overlay)):
                for intensity in (0, 3, 0):
                    sim.state.fires[pos_key(0, 4, 0)] = Record(intensity=intensity)
                    routes.append(sim.npcs._plan_walk(walker, start, goal, 0, True))
            self.assertEqual(routes[0], routes[2])
            self.assertNotEqual(routes[0], routes[1])
            self.assertGreater(len(touches), 50)
            return routes, touches

        expected = travel(_street())
        sim = _street()
        with (worker.terrain_worker() as client, outdoor.outdoor_batches(sim, client) as paths,
              spatial.spatial_batches(sim, client) as grids):
            self.assertEqual(travel(sim), expected)
            self.assertEqual(paths["batches"], 3)
            self.assertEqual(paths["corrected"], 2)
            self.assertEqual((paths["errors"], grids["errors"], grids["batches"]), (0, 0, 1))
        self.assertNotIn("_walk_predictions", vars(sim.npcs))

    @unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "local Blood build required")
    def test_native_street_respects_lru_and_live_changes(self):
        with worker.terrain_worker() as client:
            for verify in (False, True):
                sim = _street()
                state, plan = sim.state, sim.settlement_physicalization
                plan._cells[1, 0] = Cell(1, 0, "town", road_ids=("main",))
                plan._cells[2, 0] = Cell(2, 0, "town", structure_piece_uid="door", structure_piece_role="entrance")
                door = state.door_security["door"] = Record(locked=True, forced=False, lock_uid="key",
                        owner_uid="owner", keyholder_uids=(), guest_access_until={})
                plan._crossing_cells[3, 0] = "bridge"
                bridge = plan._crossings["bridge"] = Record(kind="bridge", blocked=False)
                world, resources = sim.world, sim.resources
                world.set_terrain(WorldPos(3, 0), "cliff")
                original = sim.npcs._walk_cost

                def order():
                    return tuple(world.cache._chunks), tuple(resources._feature_chunk_cache)

                def check(x, expected, wet=False, uid="walker"):
                    args = Record(uid=uid), WorldPos(x, 0), 0, wet
                    before = order()
                    self.assertEqual(original(*args), expected)
                    after = order()
                    for key in before[0]:
                        world.cache._chunks.move_to_end(key)
                    for key in before[1]:
                        resources._feature_chunk_cache.move_to_end(key)
                    self.assertEqual(sim.npcs._walk_cost(*args), expected)
                    self.assertEqual(order(), after)

                initial = order()
                with spatial.spatial_batches(sim, client, verify) as stats:
                    self.assertEqual(order(), initial)
                    self.assertEqual((stats["chunks"], stats["batches"]), (2, 1))
                    check(-1, 0)
                    check(1, 8, True)
                    check(0, 12, True)
                    check(-2, 10)
                    self.assertEqual(stats["steps"], 4)
                    check(2, 0)
                    check(2, 10, uid="owner")
                    door.locked = False
                    check(2, 10)
                    check(3, 8)
                    bridge.blocked = True
                    check(3, 0)
                    tree = pos_key(-1, 0, 0)
                    state.resource_depletion[tree] = 0
                    check(-1, 10)
                    del state.resource_depletion[tree]
                    state.crops[tree] = Record()
                    check(-1, 10)
                    del state.crops[tree]
                    key = pos_key(0, 0, 0)
                    state.fires[key] = Record(intensity=1)
                    check(0, 0)
                    del state.fires[key]
                    state.fluids[key] = Record(amount=120)
                    check(0, 28)
                    del state.fluids[key]
                    state.structures[key] = Record(structure_id="wall")
                    check(0, 0)
                    del state.structures[key]
                    resources._cache_feature_chunk((0, 0, resources._season()), ("tree",) + (None,) * 1023)
                    check(0, 0)
                    world.set_terrain(WorldPos(0, 0), "swamp")
                    check(0, 24, True)
                    plan._boards[-2, 0] = "town"
                    plan.revision += 1
                    check(-2, 0)
                    del plan._boards[-2, 0]
                    plan.revision += 1
                    check(-2, 10)
                    check(-2, 12, True)
                    world.cache._chunks.pop(ChunkKey(-1, 0, 0))
                    check(-2, 0)
                    check(-3, 0)
                    check(64, 0)
                    self.assertEqual(stats["verified"], stats["batches"] if verify else 0)
                    self.assertEqual((stats["errors"], stats["fallback"]), (0, 0))
                world.cache.loader.assert_not_called()


def _plan():
    rooms = [Record(rect=InteriorRect(-7401, -4303, 7401, 4201), uid="aisle:gallery", name="Arcade"),
             Record(rect=InteriorRect(0, -4303, 4000, 4201), uid="shop", name="Shop")]
    return Record(uid="floor", rooms=rooms, version=5, entry_x=122, entry_y=-146, walls=[],
                  stairs=[Record(rect=InteriorRect(10, -1200, 900, 1100))])


class PreparationTests(unittest.TestCase):
    def test_detached_floors_rejected_if_binding_or_door_changed(self):
        for change in ("keeper", "property", "container", "existing"):
            with self.subTest(change=change):
                entry = Record(uid="d", x=2, y=-7, z=0, owner_uid="m")
                building = Record(uid="shop", name="House")
                floor = Record(uid="interior:shop")
                store = Record(uid="chest", profile_id="box", interior_furniture_uid="", owner="m",
                               interior_space_id=floor.uid)
                state = Record(interiors={}, interior_actors={}, containers={"address": store})
                sim = Record(state=state)
                sim.interiors = InteriorSystem(sim)
                args = building, entry, [], [], None
                signature = preparation._signature(*args, preparation._stores(state, floor.uid))
                cache = {"shop": (signature, ([floor], {"chest": "new"}))}
                stats = {"adopted_rooms": 0}
                with (patch.object(preparation, "_prepare", return_value=cache),
                      patch.object(sim.interiors, "_new_floors", return_value=[]) as reference,
                      preparation.prepared_rooms(sim, [object()], stats)):
                    if change == "keeper":
                        entry.owner_uid = "n"
                    elif change == "property":
                        building.name = "Workshop"
                    elif change == "container":
                        store.owner = "player"
                    else:
                        state.interiors[floor.uid + ":floor:1"] = Record()
                    self.assertEqual(sim.interiors._new_floors(*args), [])
                    reference.assert_called_once_with(*args)
                self.assertFalse(store.interior_furniture_uid)
                self.assertNotIn(floor.uid, state.interiors)
                self.assertFalse(stats["adopted_rooms"])

    def test_replaced_drainage_and_terrain_edits_invalidate_logging_snapshot(self):
        projection = forestry.LoggingTerrain()
        hydro = Mock()
        generator = Record(hydrology=hydro)
        projection.domains[(1, 2)] = hydro.cached_domain(1, 2)
        self.assertTrue(projection.valid(generator))
        hydro.cached_domain.return_value = object()
        self.assertFalse(projection.valid(generator))
        projection.revision = 1
        projection.raw[(1, 1, "grass", "summer")] = None
        with projection.placements(Record(world=Record(revision=2)), verify=True):
            pass  # Must not attempt to patch an invalidated resource reader.

    def test_worker_failure_restores_exact_protected_aprons(self):
        plan, client = _plan(), Mock()
        original = furnishing._protected_routes
        expected = original(plan)
        client.simulation.side_effect = EOFError()
        with spatial.spatial_batches(Record(), client) as stats:
            self.assertEqual(furnishing._protected_routes(plan), expected)
        self.assertIs(furnishing._protected_routes, original)
        self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))

    @unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "local Blood build required")
    def test_native_room_and_property_geometry(self):
        plan = _plan()
        raised = Record(category="decoration", tags=(), passable=True)
        physical = SettlementPhysicalizationSystem(None, Record(settlement_pieces={"lamp": raised}), None, None)
        physical._cells[-16, -16] = Cell(-16, -16, "town", structure_piece_id="lamp")
        physical._cells[-17, -16] = Cell(-17, -16, "town", structure_piece_role="yard_gate")
        physical._cells[-9, -4] = Cell(-9, -4, "town", fixture_piece_uid="live", fixture_piece_id="lamp")
        physical._cells[-8, -5] = Cell(-8, -5, "town", road_ids=("r",))
        physical._crossing_cells[-1, -3] = "ford"
        with worker.terrain_worker() as client, spatial.spatial_batches(Record(), client, verify=True) as stats:
            first = furnishing._protected_routes(plan)
            plan.walls.append(InteriorRect(-1, -2203, 3, 3))
            self.assertEqual(len(furnishing._protected_routes(plan)), len(first)-2)
            plan.stairs.clear()
            self.assertEqual(len(furnishing._protected_routes(plan)), len(first)-3)
            self.assertEqual(stats["verified"], 3)
            masks, _ = client.simulation("ws_spatial_v1", array("i", [0]),
                                         spatial._plan_rows(physical, -16, -16), 256)
            for index, flags in enumerate(masks):
                point = WorldPos(index % 16 - 16, index // 16 - 16)
                self.assertEqual(physical.passable(point), not flags & 4)
                self.assertEqual(physical.clears_natural_feature(point), bool(flags & 1))
                self.assertEqual(bool(flags & 64), (point.x, point.y) in {(-9, -4), (-1, -3)})
