"""Authoritative excavation, cave accessibility and finite water, including Blood."""
import sys
import unittest
from types import SimpleNamespace

from tests import test_phase4_miners as miners
from tools.blood_terrain.nature import nature_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey, WorldPos, chunk_origin
from worldseed.entities.components import Inventory
from worldseed.sim.commands import BailShaftCommand, GatherCommand, SurveyMineCommand, VerticalMoveCommand, ExcavateShaftCommand
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.mine_water import bail
from worldseed.systems.mine_survey import sound
from worldseed.systems.state import FluidCell, IrrigationChannel, LivingWorldState


class WorkingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def fixture(self):
        state, town, npc, world, physical, _, _, mining = miners.Phase4MinerProfessionTests.fixture(self)
        environment = EnvironmentSystem(state, self.registry, b"mine", None, world)
        return SimpleNamespace(
            state=state, world=world, mining_profession=mining, environment=environment, town=town, npc=npc,
            player_pos=WorldPos(5, 5), registry=self.registry, interiors=SimpleNamespace(player_presence=lambda: None),
            building=physical, player_skill=lambda _: 4,
        )

    def test_face_requires_an_open_path_and_intact_ladder(self):
        s = self.fixture()
        for x, y in ((6, 5), (7, 4), (7, 6), (8, 5)):
            s.world.set_terrain(WorldPos(x, y, -3), "core:cave_wall")
        s.player_pos = WorldPos(5, 5, -3)
        self.assertNotIn("iron", sound(s)[1].lower())
        s.world.set_terrain(WorldPos(6, 5, -3), "core:cave_floor")
        self.assertIn("iron", sound(s)[1].lower())
        task = s.mining_profession.plan_work(s.npc, s.town, 100)[1]
        s.npc.x = s.npc.y = 5
        s.environment.add_water(WorldPos(5, 5, -2), 220)
        self.assertEqual(s.mining_profession.transition(s.npc, task, 120), "active")
        self.assertNotIn("started_minute", task)
        s.world.set_terrain(WorldPos(5, 5, -2), "core:cave_wall")
        self.assertEqual(s.mining_profession.transition(s.npc, task, 135), "failed")
        self.assertEqual(s.npc.z, 0)

    def test_surface_sound_warns_of_water_without_identifying_buried_loot(self):
        s = self.fixture()
        s.player_pos = WorldPos(3, 2, 0)
        below = s.player_pos.moved(0, 0, -1)
        s.world.set_terrain(below, "core:aquifer")
        self.assertIn("flooding", sound(s)[1])
        s.world.set_terrain(below, "core:relic_cache")
        self.assertIn("open chamber", sound(s)[1])
        self.assertNotIn("relic", sound(s)[1])

    def test_assigned_output_then_flood_at_completion(self):
        s = self.fixture()
        s.npc.assigned_process_id = "core:coal_mining"
        s.world.set_terrain(WorldPos(7, 5, -1), "core:coal_seam")
        s.mining_profession.plan_work(s.npc, s.town, 100)
        trip = next(iter(s.state.mining_trips.values()))
        self.assertEqual("core:coal", trip.ore_item_id)
        s.npc.x, s.npc.y, s.npc.z = trip.stand_x, trip.stand_y, trip.target_z
        s.environment.add_water(WorldPos(s.npc.x, s.npc.y, s.npc.z), 220)
        self.assertFalse(s.mining_profession.complete_extract(s.npc, trip.uid, 150))
        self.assertFalse(s.npc.inventory)
        self.assertEqual("core:coal_seam", s.world.tile_at(WorldPos(7, 5, -1)).terrain.id)

    def test_miners_can_use_dug_mouth_and_reserve_distinct_faces(self):
        from copy import deepcopy
        s = self.fixture()
        s.world.generator.caves.entrances_near = lambda *args: ()
        s.world.excavated_mouths_near = lambda x, y: (WorldPos(5, 5),)
        s.world.set_terrain(WorldPos(3, 5, -3), "core:iron_vein")
        other = deepcopy(s.npc)
        other.uid = "npc:other"
        s.state.npcs[other.uid] = other
        for npc in (s.npc, other):
            self.assertTrue(s.mining_profession.plan_work(npc, s.town, 100))
        self.assertEqual({(3, 5, -3), (7, 5, -3)}, {
            (trip.target_x, trip.target_y, trip.target_z) for trip in s.state.mining_trips.values()
        })

    def test_bail_to_adjacent_channel_uses_actual_volume_and_capacity(self):
        s = self.fixture()
        s.environment.add_water(WorldPos(5, 5, -1), 220)
        channel = s.state.channels["5,4,0"] = IrrigationChannel(5, 4, 1, water=80)
        self.assertFalse(bail(s, Inventory({}))[0])
        self.assertTrue(bail(s, Inventory({"core:waterskin": 1}))[0])
        self.assertEqual(100, channel.water)
        self.assertEqual(200, s.state.fluids["5,5,-1"].amount)
        self.assertEqual(s.state.fluids, LivingWorldState.from_dict(s.state.to_dict()).fluids)

    def test_no_spill_through_solid_rock_or_brine(self):
        s = self.fixture()
        p = WorldPos(5, 5, -1)
        s.environment.add_water(p, 255)
        s.world.set_terrain(p.moved(0, 0, -1), "core:cave_wall")
        s.world.set_terrain(p.moved(1, 0), "core:cave_wall")
        s.state.fluids["5,4,-1"] = FluidCell(5, 4, -1, "brine", 1, 7)
        s.environment._flow_fluids()
        self.assertNotIn("5,5,-2", s.state.fluids)
        self.assertNotIn("6,5,-1", s.state.fluids)
        self.assertEqual(1, s.state.fluids["5,4,-1"].amount)
        self.assertEqual(16, s.state.fluids["5,6,-1"].amount)
        self.assertEqual(256, sum(f.amount for f in s.state.fluids.values()))

    def trip(self, s):
        mine, npc = s.mining_profession, s.npc
        tasks = mine.plan_work(npc, s.town, 100)
        trip = next(iter(s.state.mining_trips.values()))
        npc.x = npc.y = 5
        self.assertEqual("active", mine.transition(npc, tasks[1], 120))
        self.assertEqual("completed", mine.transition(npc, tasks[1], 150))
        npc.x, npc.y = trip.stand_x, trip.stand_y
        self.assertTrue(mine.complete_extract(npc, trip.uid, 180))
        self.assertFalse(mine.complete_extract(npc, trip.uid, 185))
        npc.x = npc.y = 5
        self.assertEqual("active", mine.transition(npc, tasks[5], 200))
        self.assertEqual("completed", mine.transition(npc, tasks[5], 230))
        storage = next(iter(s.state.containers.values()))
        npc.x, npc.y = storage.x, storage.y
        storage.capacity_mass_g = self.registry.items[trip.ore_item_id].mass_g
        self.assertTrue(mine.deposit(npc, s.town, trip.uid, storage.uid, 280))
        self.assertEqual(trip.status, "returning")
        storage.capacity_mass_g = 320000
        self.assertTrue(mine.deposit(npc, s.town, trip.uid, storage.uid, 290))
        self.assertEqual(trip.status, "completed")
        self.assertEqual(trip.extracted_quantity, trip.delivered_quantity)
        self.assertEqual(trip.delivered_quantity, storage.items[trip.ore_item_id])
        self.assertFalse(npc.inventory)
        self.assertFalse(s.town.stocks.get(trip.ore_item_id))
        return tasks

    def test_partial_bin_deposit_keeps_unloaded_cargo_on_worker(self):
        self.trip(self.fixture())

    def test_actual_shaft_survey_bail_and_exposed_aquifer(self):
        from tests.test_rc5_gameplay import RC5GameplayTests
        items = {"core:iron_pick": 1, "core:wood": 2, "core:waterskin": 1}
        td, db, _, world, _, pid, sim = RC5GameplayTests().make_sim(seed=b"shaft-sound", z=-1, items=items)
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        sim.state.player_readied_weapon = "core:iron_pick"
        pos = sim.player_pos
        lower = pos.moved(0, 0, -1)
        world.set_terrain(pos, "core:shaft")
        surface = pos.moved(0, 0, 1)
        world.set_terrain(surface, "core:cave_mouth")
        self.assertIn(surface, world.excavated_mouths_near(0, 0))
        self.assertNotIn(surface, world.excavated_mouths_near(33, 0))
        world.set_terrain(lower, "core:cave_wall")
        world.set_terrain(pos.moved(1, 0), "core:cave_floor")
        sim.execute(ExcavateShaftCommand(pid))
        self.assertEqual("core:shaft", world.tile_at(lower).terrain.id)
        self.assertEqual(0, items.get("core:wood", 0))
        sim.environment.add_water(lower, 220)
        sim.execute(VerticalMoveCommand(pid, -1))
        self.assertEqual(pos, sim.player_pos)
        sim.execute(BailShaftCommand(pid))
        self.assertEqual(156, sim.environment.fluid_at(lower).amount)
        sim.execute(VerticalMoveCommand(pid, -1))
        self.assertEqual(lower, sim.player_pos)
        rock = lower.moved(1, 0)
        world.set_terrain(rock, "core:aquifer")
        sim.execute(SurveyMineCommand(pid))
        self.assertTrue(any("Aquifer" in entry.message for entry in sim.log))
        before = sum(cell.amount for cell in sim.state.fluids.values())
        sim.execute(GatherCommand(pid, 1, 0))
        self.assertEqual("core:cave_floor", world.tile_at(rock).terrain.id)
        self.assertEqual(before + 200, sum(cell.amount for cell in sim.state.fluids.values()))

    def test_sparse_cave_reader_matches_real_chunks_and_saved_excavation(self):
        from worldseed.world.generator import WorldGenerator
        from worldseed.world.world import World
        generator = WorldGenerator(b"mine-sparse", self.registry)
        key = next(k for k in (ChunkKey(i, -1, -2) for i in range(-120, 121)) if generator.sites.has_site(k))
        other = next(k for k in (ChunkKey(i, 0, -3) for i in range(8)) if not generator.sites.has_site(k))
        source = SimpleNamespace(load_chunk_deltas=lambda k: {(3, 4): "core:shaft"})
        world = World(generator, self.registry, source, auto_hydrology=False)
        read = world.underground_reader()
        for k in (key, other):
            origin = chunk_origin(k)
            positions = [origin.moved(x, y) for x in range(0, 32, 3) for y in range(0, 32, 4)]
            projections = [read(p) for p in positions]
            self.assertIsNone(world.cache.peek(k))
            self.assertEqual(projections, [world.tile_at(p) for p in positions])
            self.assertEqual("core:shaft", read(origin.moved(3, 4)).terrain.id)
            world.set_terrain(origin, "core:coal_seam")
            self.assertEqual("core:coal_seam", world.underground_reader()(origin).terrain.id)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_paths_assays_mining_trip_and_conserved_flood(self):
        a, b = self.fixture(), self.fixture()
        tasks = self.trip(a)
        with terrain_worker() as client, nature_batches(b, client, verify=True) as stats:
            self.assertEqual(tasks, self.trip(b))
            self.assertEqual(a.world.deltas, b.world.deltas)
            for sim in (a, b):
                for z, amount in ((0, 255), (-1, 254), (-2, 245), (-3, 15)):
                    sim.environment.add_water(WorldPos(5, 5, z), amount)
            b.state.fluids = dict(reversed(list(b.state.fluids.items())))
            for _ in range(12):
                for sim in (a, b):
                    sim.environment._flow_fluids()
                    self.assertEqual(769, sum(f.amount for f in sim.state.fluids.values()))
                    self.assertTrue(all(0 < f.amount <= 255 for f in sim.state.fluids.values()))
                self.assertEqual(a.state.to_dict(), b.state.to_dict())
            for width in range(3, 38, 2):
                cells = [int((i * 31 + width * 5) % 17 > 4) for i in range(width * width)]
                cells[len(cells)//2] = 1
                self.assertEqual(a.mining_profession._survey(cells, width),
                                 b.mining_profession._survey(cells, width))
            assays = [(3 + i, i % 7, i * 4, i % 23, i % 11, i % 9, i % 2, i, i % 17, 3, i % 2)
                      for i in range(256)]
            self.assertEqual(a.mining_profession._assays(assays), b.mining_profession._assays(assays))
            for key in ("survey", "mining", "fluids"):
                self.assertGreater(stats[key], 0)
            self.assertEqual(stats["batches"], stats["verified"])
            self.assertEqual(stats["errors"] + stats["fallback"], 0)
