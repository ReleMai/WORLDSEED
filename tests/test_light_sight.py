"""Actual discovery, moving lights and GPU admission in a prepared clearing."""
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from tools.gpu_qa_scene import PreparedWeather
from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.live_gpu_scene import capture_live_scene, player_foot
from worldseed.presentation.worldspace import WorldCamera
from worldseed.sim.engine import Simulation
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import FireCell, NPCState, RoofState, StructureInstance, pos_key


class LightSightTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.fixture = build_fixture('camp', self.registry, Path(directory),
                                     width=640, height=480, zoom=28, game_minute=1300)
        self.addCleanup(self.fixture.close)
        self.sim = sim = self.fixture.sim
        sim.environment.weather = PreparedWeather('clear')
        sim.state.fires.clear()
        sim.state.structures.clear()
        sim.discovered_tiles_set.clear()
        # The fixture disables discovery at startup. Use the real observer.
        sim._discover = Simulation._discover.__get__(sim)
        self.assertEqual(sim.visibility_radius(sim.player_pos), 3)
        self.lamp = (259, 256, 0)
        self.edge = (261, 256, 0)

    def observe(self):
        self.sim._discover(self.sim.player_pos)
        return self.sim.visible_tiles_set

    def actor(self, uid, role, cell):
        npc = NPCState(uid, 'Walker', 26, role, [], *cell, '', '')
        self.sim.state.npcs[uid] = npc
        self.sim.npcs.rebuild_spatial_index()
        return npc

    def test_lantern_joins_live_sight_but_next_lantern_cannot_chain(self):
        sim = self.sim
        for x in (259, 261):
            sim.settlement_physicalization._cells[x,256] = PhysicalizedSettlementCell(
                x, 256, 'town', fixture_piece_id='core:street_lantern')
        seen = self.observe()
        self.assertIn(pos_key(*self.edge), seen)
        self.assertIn(pos_key(261,257,0), seen)
        self.assertNotIn(pos_key(261,258,0), seen)
        self.assertNotIn(pos_key(262,256,0), seen)
        self.assertIn(pos_key(*self.edge), sim.discovered_tiles_set)
        self.assertIsNotNone(sim.state.exterior_memory.get(self.edge))
        # A dawn lamp cannot grant sight even when the weather keeps it dark.
        sim.clock.minute = sim.state.clock_minute = 360
        with patch.object(sim, 'visibility_radius', return_value=3):
            self.assertNotIn(pos_key(*self.edge), self.observe())

    def test_charcoal_glows_one_ring_only_until_ready_in_both_yards(self):
        from worldseed.systems import charcoal
        sim=self.sim
        camera=WorldCamera(player_foot(sim),640,480,28)
        key=pos_key(*self.lamp)
        near=pos_key(260,256,0)
        for kind in ("player","fixture","structure"):
            with self.subTest(kind=kind):
                sim.state.structures.clear()
                sim.state.charcoal_stacks.clear()
                sim.settlement_physicalization._cells.pop(self.lamp[:2],None)
                uid="stack:"+key if kind=="player" else "town:bin"
                if kind=="player":
                    sim.state.structures[key]=StructureInstance(charcoal.STACK,*self.lamp)
                else:
                    placement={kind+"_piece_id":charcoal.BIN,kind+"_piece_uid":uid}
                    sim.settlement_physicalization._cells[self.lamp[:2]]=PhysicalizedSettlementCell(
                        *self.lamp[:2],"town",**placement)
                sim.clock.minute=sim.state.clock_minute=1300
                self.assertNotIn(near,self.observe())
                self.assertTrue(charcoal.load(sim.state,uid,"player" if kind=="player" else "town",70,941))
                seen=self.observe()
                self.assertIn(near,seen)
                self.assertNotIn(pos_key(*self.edge),seen)
                before=self.fixture.authority_fingerprint()
                fires=capture_live_scene(sim,camera).fires
                self.assertEqual(before,self.fixture.authority_fingerprint())
                ember,=[f for f in fires if f.cell==self.lamp]
                self.assertTrue(ember.embers and ember.structure)
                self.assertTrue(ember.vent)
                self.assertTrue(0<ember.intensity<40)
                self.assertTrue(ember.spill & (1<<13))
                self.assertFalse(ember.spill & (1<<14))
                sim.state.structures[near]=StructureInstance("core:wood_wall",260,256,0)
                self.assertNotIn(near,self.observe())
                del sim.state.structures[near]
                sim.clock.minute=sim.state.clock_minute=1301
                self.assertNotIn(near,self.observe())
                self.assertNotIn(self.lamp,{f.cell for f in capture_live_scene(sim,camera).fires})

    def test_yard_kiln_has_live_sight_and_smoke_only_while_firing(self):
        from worldseed.systems import kilns, pottery
        sim = self.sim
        camera = WorldCamera(player_foot(sim),640,480,28)
        sim.settlement_physicalization._cells[self.lamp[:2]] = PhysicalizedSettlementCell(
            *self.lamp[:2], "town", fixture_piece_id=pottery.KILN, fixture_piece_uid="town:kiln")
        self.assertNotIn(pos_key(*self.edge), self.observe())
        sim.state.kiln_loads["town:kiln"] = [dict(start=1300,cracked=None)] + [None]*5
        self.assertIn(pos_key(*self.edge), self.observe())
        scene = capture_live_scene(sim,camera)
        fire, = (f for f in scene.fires if f.cell == self.lamp)
        self.assertIn(fire.vent, {o.uid for o in scene.objects if o.content_id==pottery.KILN})
        sim.clock.minute = sim.state.clock_minute = 1300 + kilns.FIRING
        self.assertNotIn(pos_key(*self.edge), self.observe())
        self.assertNotIn(self.lamp, {f.cell for f in capture_live_scene(sim,camera).fires})

    def test_fire_extinction_retires_actor_but_keeps_static_memory(self):
        sim = self.sim
        fire = sim.state.fires['flame'] = FireCell(*self.lamp, 80, 55)
        self.actor('traveller', 'farmer', self.edge)
        camera = WorldCamera(player_foot(sim), 640, 480, 28)
        self.observe()
        before = self.fixture.authority_fingerprint()
        snapshot = capture_live_scene(sim, camera)
        self.assertEqual(before, self.fixture.authority_fingerprint())
        self.assertIn(self.edge, snapshot.current_cells)
        self.assertIn('npc:traveller', {a.uid for a in snapshot.actors})
        fire.fuel = 0
        self.observe()
        snapshot = capture_live_scene(sim, camera)
        self.assertIn(self.edge, snapshot.remembered_cells)
        self.assertNotIn(self.edge, snapshot.current_cells)
        self.assertFalse(snapshot.actors)

    def test_fueled_station_respects_rain_roofs_and_cold_ashes(self):
        sim = self.sim
        station = StructureInstance('core:campfire', *self.lamp, fuel_until=1500)
        sim.state.structures[pos_key(*self.lamp)] = station
        self.assertIn(pos_key(*self.edge), self.observe())
        with patch.object(sim.building, 'wet_station', return_value=True):
            self.assertNotIn(pos_key(*self.edge), self.observe())
        sim.state.roofs[pos_key(*self.lamp)] = RoofState('core:roof', *self.lamp)
        self.assertNotIn(pos_key(*self.edge), self.observe())
        sim.state.roofs.clear()
        station.fuel_until = 1200
        self.assertNotIn(pos_key(*self.edge), self.observe())

    def test_hidden_source_player_ray_corner_and_unprepared_ground(self):
        sim = self.sim
        sim.state.fires['fire'] = FireCell(*self.lamp, 80, 55)
        for x, y in ((258,256), (260,256), (259,257), (258,257)):
            with self.subTest(wall=(x,y)):
                sim.state.structures.clear()
                sim.state.structures[pos_key(x,y,0)] = StructureInstance('core:wood_wall', x, y, 0)
                self.assertNotIn(pos_key(260,257,0), self.observe())
        sim.state.structures.clear()
        read = sim.world.prepared_tile_at
        with patch.object(sim.world, 'prepared_tile_at',
                          side_effect=lambda p: None if p.x == 260 else read(p)):
            self.assertNotIn(pos_key(*self.edge), self.observe())
        self.assertIn(pos_key(*self.edge), self.observe())

    def test_bonfire_stops_at_mature_trees_and_follows_real_depletion(self):
        from worldseed.config import CHUNK_SIZE
        sim = self.sim
        sim.settlement_physicalization._cells[259,256] = PhysicalizedSettlementCell(
            259, 256, 'camp', fixture_piece_id='core:camp_bonfire')
        trees = [None] * (CHUNK_SIZE * CHUNK_SIZE)
        trees[4] = 'core:oak_tree'
        sim.resources._cache_feature_chunk((8, 8, sim.resources._season()), tuple(trees))
        self.assertNotIn(pos_key(*self.edge), self.observe())
        sim.state.resource_depletion[pos_key(260,256,0)] = sim.clock.minute
        self.assertIn(pos_key(*self.edge), self.observe())

    def test_patrol_step_retracts_torch_without_moving_player(self):
        sim = self.sim
        npc = self.actor('watch', 'guard', self.lamp)
        sim.set_free_movement_enabled(True)
        npc.fx = .95
        npc.tasks = [dict(kind='move', x=260, y=256, _local_path=[[260,256]])]
        sim.state.interior_actors[npc.uid] = InteriorActor('closed', 1, 2)
        self.assertNotIn(pos_key(*self.edge), self.observe())
        sim.state.interior_actors.clear()
        sim.state.combat_recovery[npc.uid] = 1301
        self.assertNotIn(pos_key(*self.edge), self.observe())
        sim.state.combat_recovery.clear()
        self.assertIn(pos_key(*self.edge), self.observe())
        self.assertTrue(sim.update_free_movement(.1))
        self.assertEqual(npc.x, 260)
        self.assertNotIn(pos_key(*self.edge), sim.visible_tiles_set)
        self.assertIn(pos_key(*self.edge), sim.discovered_tiles_set)
