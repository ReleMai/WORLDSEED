"""The first night uses the real forest, wound, encounter and save authorities."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.entities.components import Inventory, Position, Vitals
from worldseed.sim.engine import Simulation
from worldseed.systems import night_start, night_visitors
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.state import NPCState, LivingWorldState
from worldseed.world.chunk import Chunk


class NightStartTests(unittest.TestCase):
    def setUp(self):
        self.center = WorldPos(80,80)
        self.base, _ = prepared_engine(self, state=LivingWorldState())
        self.base.entities.get(self.base.player_id, Position).value = self.center
        self.base.entities.get(self.base.player_id, Inventory).items.clear()
        self.world = self.base.world
        self.key = ChunkKey(2,2,0)
        chunk = Chunk.empty(self.key)
        for i in range(len(chunk.terrain)):
            chunk.terrain[i] = self.base.registry.terrain_index("core:forest")
        self.world.cache.put(self.key,chunk)
        self.trees = ((13,17),(20,13),(11,18),(20,20),(14,12),(16,13))

    def prepared(self, state, trees):
        resources = ResourceSystem(state,self.base.registry,self.base.seed,self.world)
        values = [None] * (CHUNK_SIZE*CHUNK_SIZE)
        for x,y in trees:
            values[x+y*CHUNK_SIZE] = "core:oak_tree"
        with patch.object(resources,"_build_feature_chunk",return_value=tuple(values)):
            resources.pre_generate(self.center,0,persist=False)
        return resources

    def open(self, state, new):
        resources = self.prepared(state,self.trees)
        with patch.object(Simulation, "_ensure_nearby_world"):
            return Simulation(self.world,self.base.entities,self.base.registry,0,state,self.base.seed,
                              resources_system=resources,new_wilderness=new)

    @staticmethod
    def wave(sim):
        return {uid:c for uid,c in sim.state.creatures.items() if c.species_id in night_visitors.KINDS}

    def test_one_nonlethal_fall_and_two_live_hunters_before_discovery(self):
        state = LivingWorldState(player_origin=night_start.ORIGIN,clock_minute=night_start.START_MINUTE)
        sim = self.open(state,True)
        p = sim.player_pos
        self.assertEqual(p,self.center)
        self.assertEqual(sim.environment.lighting.at(sim.clock.minute).phase,"night")
        self.assertEqual(set(sim.discovered_tiles_set),sim.visible_tiles_set)
        v = sim.entities.get(sim.player_id,Vitals)
        self.assertEqual(v.max_hp-v.hp,2)
        self.assertGreater(v.pain,0)
        self.assertEqual(len(state.player_wounds),1)
        self.assertFalse(state.player_wounds[0]["bleeding"])
        self.assertFalse(state.player_wounds[0]["fracture"])
        self.assertFalse(state.player_equipment)
        self.assertFalse(sim.entities.get(sim.player_id,Inventory).items)
        self.assertTrue(sim.combat_active())
        self.assertEqual(state.last_monster_night,0)
        self.assertEqual({c.species_id for c in self.wave(sim).values()},set(night_visitors.KINDS))
        for c in self.wave(sim).values():
            pos = WorldPos(c.x,c.y,c.z)
            self.assertTrue(10 <= abs(c.x-p.x)+abs(c.y-p.y) <= 15)
            self.assertFalse(sim.resources.blocks_movement(pos))
            self.assertEqual(c.behavior,"pursue")
            self.assertEqual((c.threat_x,c.threat_y),(p.x,p.y))

    def test_reload_keeps_a_defeated_hunter_dead_and_sunrise_clears_the_other(self):
        state = LivingWorldState(player_origin=night_start.ORIGIN,clock_minute=night_start.START_MINUTE)
        sim = self.open(state,True)
        state.creatures.pop(night_visitors.identity(0,0))
        hp = sim.entities.get(sim.player_id,Vitals).hp
        saved = LivingWorldState.from_dict(state.to_dict())
        with patch.object(night_start,"begin",side_effect=AssertionError("replayed opening")):
            reloaded = self.open(saved,False)
        night_visitors.update(reloaded)
        self.assertEqual(reloaded.player_pos,sim.player_pos)
        self.assertEqual(saved.player_origin,night_start.ORIGIN)
        self.assertEqual(saved.player_wounds,state.player_wounds)
        self.assertEqual(reloaded.entities.get(reloaded.player_id,Vitals).hp,hp)
        self.assertEqual(self.wave(reloaded),self.wave(sim))
        saved.clock_minute = reloaded.clock.minute = 1440 + 360
        night_visitors.update(reloaded)
        self.assertFalse(self.wave(reloaded))

    def test_clearings_require_prepared_trees_away_from_other_people(self):
        sim = self.base
        sim.resources = self.prepared(sim.state,self.trees)
        with patch.object(self.world.generator,"generate_chunk",side_effect=AssertionError("unprepared")):
            before = sim.state.to_dict()
            actual = night_start.clearing(sim,self.center)
            self.assertEqual(night_start.clearing(sim,self.center),actual)
            self.assertEqual(sim.state.to_dict(),before)
            sim.state.npcs["n"] = NPCState("n","Sam",31,"hunter",[],81,80,0,"v","")
            sim.npcs.rebuild_spatial_index()
            with self.assertRaisesRegex(RuntimeError,"isolated woodland"):
                night_start.clearing(sim,self.center)
            sim.state.npcs.clear()
            sim.npcs.rebuild_spatial_index()
            sim.resources = self.prepared(sim.state,())
            with self.assertRaisesRegex(RuntimeError,"isolated woodland"):
                night_start.clearing(sim,self.center)

    def test_hunters_cannot_cross_a_barrier_or_cut_off_the_only_exit(self):
        p = WorldPos(0,0)
        self.assertFalse(night_start._approaches(p,lambda q: q.x==0 and q.y>0,0))
        pair = night_start._approaches(p,lambda q: abs(q.y)<=2,0)
        self.assertEqual(len(pair),2)
        self.assertTrue(all(abs(q.y)<=2 and q.x>0 for q in pair))

    def test_survey_is_repeatable_without_world_realization(self):
        world = SimpleNamespace(generator=self.world.generator,registry=self.base.registry)
        p = night_start.forest_region(world)
        self.assertEqual(p,night_start.forest_region(world))
        self.assertEqual(self.world.generator.terrain_at(p),"core:forest")

    def test_standard_wilderness_keeps_its_daytime_start(self):
        state = LivingWorldState(player_origin="wilderness")
        sim = self.open(state,True)
        self.assertEqual(sim.clock.minute,480)
        self.assertFalse(self.wave(sim))
        self.assertFalse(state.player_wounds)
        self.assertEqual(state.last_monster_night,-2)
