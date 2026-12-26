"""A habitable starting position is a choice over existing ground and supplies."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.sim.engine import Simulation
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.state import CreatureState, LivingWorldState, pos_key
from worldseed.systems.wilderness_start import SEARCH_STEPS, wilderness_start
from worldseed.world.start_sites import land_sites


class SeedSearchTests(TestCase):
    def test_ring_search_keeps_exhaustive_penalty_and_tie_order(self):
        def climate(pos):
            return SimpleNamespace(elevation=35000 + pos.x if pos.y < 5000 else 13000,
                                   temperature=10000 if pos.x < 0 else 32000,
                                   moisture=21000 if pos.y >= 0 else 34000)

        exhaustive = sorted((max(abs(x), abs(y)) + abs(x)//180 + 220*(x < 0) + 220*(y >= 0),
                             abs(x)+abs(y), x, y)
                            for x in range(-6144, 6145, 192) for y in range(-6144, 5000, 192))
        self.assertEqual(list(land_sites(SimpleNamespace(sample_fields=climate))), exhaustive)

    def test_early_land_skips_distant_terrain_and_ocean_keeps_wider_fallback(self):
        visits = []

        def sample(pos):
            visits.append(pos)
            return SimpleNamespace(elevation=35000 if pos == site else 0,
                                   temperature=35000, moisture=32000)

        generator = SimpleNamespace(sample_fields=sample)
        site = WorldPos(0, 0)
        self.assertEqual(next(land_sites(generator)), (0, 0, 0, 0))
        self.assertEqual(visits, [site])
        site = WorldPos(-12288, 12288)
        self.assertEqual(list(land_sites(generator)), [(12288, 24576, site.x, site.y)])


class WildernessStartTests(TestCase):
    def setUp(self):
        self.center = WorldPos(8, 15)
        self.sim, self.db = prepared_engine(self, state=LivingWorldState(), position=self.center)
        self.sim.entities.get(self.sim.player_id, Inventory).items.clear()

    def prepare(self, placements):
        values = [None] * (CHUNK_SIZE ** 2)
        for (x, y), feature in placements.items():
            values[y * CHUNK_SIZE + x] = 'core:' + feature
        resources = self.sim.resources
        with patch.object(resources, '_build_feature_chunk', return_value=tuple(values)):
            resources.pre_generate(self.center, 0)

    def test_new_start_discovers_only_final_site_and_reload_does_not_move(self):
        self.prepare({(23, 15): 'loose_stone', (23, 16): 'fallen_branches', (24, 15): 'wild_onion_patch'})
        sim = self.sim
        state = LivingWorldState()
        resources = ResourceSystem(state, sim.registry, sim.seed, sim.world)
        resources.pre_generate(self.center, 0)
        with patch.object(Simulation, '_ensure_nearby_world'):
            started = Simulation(sim.world, sim.entities, sim.registry, 0, state, sim.seed,
                                 resources_system=resources, new_wilderness=True)
        chosen = started.player_pos
        self.assertGreater(chosen.x - self.center.x, started.visibility_radius(chosen))
        self.assertEqual(set(started.discovered_tiles_set), started.visible_tiles_set)
        for x, y in ((23, 15), (23, 16), (24, 15)):
            self.assertIn(pos_key(x, y, 0), started.visible_tiles_set)
        self.assertEqual(started.entities.get(started.player_id, Inventory).items, {})
        with patch('worldseed.systems.wilderness_start.wilderness_start', side_effect=AssertionError('resited')):
            reloaded, _ = reload_engine(self, started, self.db)
        self.assertEqual(reloaded.player_pos, chosen)

    def test_forage_across_impassable_river_and_tool_gated_rock_are_excluded(self):
        sim = self.sim
        self.prepare({(23, 15): 'loose_stone', (23, 16): 'fallen_branches',
                      (24, 15): 'wild_onion_patch', (16, 15): 'surface_boulder'})
        for y in range(CHUNK_SIZE):
            sim.world.set_terrain(WorldPos(17, y), 'core:river')
        self.assertEqual(wilderness_start(sim, self.center), self.center)

    def test_freshwater_is_useful_but_saltwater_cannot_draw_the_player(self):
        self.prepare({})
        world = self.sim.world
        world.set_terrain(WorldPos(25, 15), 'core:ocean_wade')
        self.assertEqual(wilderness_start(self.sim, self.center), self.center)
        world.set_terrain(WorldPos(25, 15), 'core:river_shallow')
        chosen = wilderness_start(self.sim, self.center)
        self.assertEqual(chosen, WorldPos(15, 15))
        self.assertNotIn('water', world.prepared_tile_at(chosen).terrain.tags)

    def test_threat_and_occupied_cells_are_avoided_without_mutation_or_generation(self):
        self.prepare({})
        sim = self.sim
        creatures = sim.state.creatures
        creatures['wolf'] = CreatureState('wolf', 'core:wolf', 0, 15, 0, 90)
        creatures['deer'] = CreatureState('deer', 'core:deer', 16, 15, 0, 90)
        before = deepcopy(sim.state.to_dict())
        with patch.object(sim.world.generator, 'generate_chunk', side_effect=AssertionError('generated')), \
             patch.object(ResourceSystem, '_raw_feature', side_effect=AssertionError('unprepared')), \
             patch.object(sim.world, 'prepared_tile_at', wraps=sim.world.prepared_tile_at) as read:
            chosen = wilderness_start(sim, self.center)
            self.assertLessEqual(read.call_count, 1 + 2 * SEARCH_STEPS * (SEARCH_STEPS + 1))
            self.assertEqual(wilderness_start(sim, self.center), chosen)
        self.assertGreater(abs(chosen.x) + abs(chosen.y - 15), sim.registry.species['core:wolf'].vision)
        self.assertNotEqual(chosen, WorldPos(16, 15))
        self.assertEqual(sim.state.to_dict(), before)

    def test_missing_placement_cache_does_not_mean_unobstructed_ground(self):
        self.sim.state.creatures['wolf'] = CreatureState('wolf', 'core:wolf', 0, 15, 0, 90)
        with patch.object(self.sim.world, 'prepared_tile_at', side_effect=AssertionError('unprepared')):
            self.assertEqual(wilderness_start(self.sim, self.center), self.center)

    def test_missing_terrain_is_not_a_path_to_distant_resources(self):
        self.prepare({(23, 15): 'fallen_branches', (24, 15): 'wild_onion_patch'})
        sim = self.sim
        lookup = sim.world.prepared_tile_at
        def prepared(pos):
            self.assertLessEqual(pos.x, 14)
            return lookup(pos) if pos.x < 14 else None
        with patch.object(sim.world, 'prepared_tile_at', side_effect=prepared), \
             patch.object(sim.world, 'tile_at', side_effect=AssertionError('unprepared terrain')):
            self.assertEqual(wilderness_start(sim, self.center), self.center)

    def test_projected_tree_cannot_trap_a_new_character(self):
        self.prepare({(self.center.x, self.center.y): 'willow_tree'})
        chosen = wilderness_start(self.sim, self.center)
        self.assertEqual(abs(chosen.x - self.center.x) + abs(chosen.y - self.center.y), 1)
        self.assertFalse(self.sim.resources.blocks_movement(chosen))
