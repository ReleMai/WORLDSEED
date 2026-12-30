"""Detached snapshot, startup drainage, weather and live ecology parity."""
from __future__ import annotations

from array import array
from copy import deepcopy
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock

from tools.blood_terrain.nature import nature_batches, nature_creation
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry, CropDef
from worldseed.core.coords import WorldPos
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.hunting import HuntingSystem
from worldseed.systems.route_planner import RoutePlanner
from worldseed.systems.state import (
    CreatureState, CropPlot, FireCell, FluidCell, LivingWorldState, PopulationCohort, RoofState,
    SoilState, StructureInstance, pos_key,
)
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.regional_civilization import RegionalCivilizationPlanner


def _climate(i):
    return Row(precipitation_potential=65535 - (i * 157) % 60000, humidity=65535 - (i * 617) % 38000,
               wind_strength=(i * 167) % 65536, prevailing_wind_dx=(i * 31) % 2049 - 1024,
               prevailing_wind_dy=1024 - (i * 157) % 2049, continentality=(i * 5333) % 65536,
               mean_temperature=(i * 3989) % 65536, maritime_influence=(i * 1457) % 65536)


def _generator():
    def fields(pos):
        # A mix of flat shelves, steps and depressions across negative coordinates.
        return Row(elevation=22000 + ((pos.x // 64 + (pos.y // 32) ** 2) % 21) * 1200,
                   temperature=(pos.x * 199 + pos.y * 13) % 65536, fertility=53000,
                   moisture=(pos.x * pos.y + 45000) % 65536)

    return Row(version=9, world_seed=b"hydro", sample_fields=fields,
               climate_at=lambda pos: _climate((pos.x * 17 + pos.y) % 241))


def _simulation():
    state = LivingWorldState()
    plant = CropDef("grain", "grain", "seed", "bread", 50, 18, 79, 2, 1, 2, ("spring", "summer"))
    registry = Row(crops={plant.id: plant}, structures={"wood": Row(tags=("flammable",), name="Roof")},
                   species={diet: Row(diet=diet, carrying_capacity=48, mortality=i * 12, reproduction=i * 70)
                            for i, diet in enumerate(("herbivore", "omnivore", "carnivore", "other"), 1)})
    world = Row(generator=_generator())
    history = Mock()
    env = EnvironmentSystem(state, registry, b"nature", history, world)
    ecology = EcologySystem(state, registry, b"nature", world)
    for i in range(12):
        x, y, z = i - 7, 3, 0
        key = pos_key(x, y, z)
        state.crops[key] = CropPlot("grain", x, y, z, 0, 18*i, 9*i, 100 - 9*i, False, 6*i)
        if i % 3 != 0:
            state.soils[key] = SoilState(x, y, z, 100 - 9*i, 60, 45, disease_pressure=i * 9)
        if i % 2 == 1:
            state.roofs[key] = RoofState("wood", x, y, z, condition=2)
        if i < 6:
            state.fires[key] = FireCell(x, y, z, 105 - i, 400)
            state.structures[key] = StructureInstance("wood", x, y, z, condition=3)
    for x, y, z, amount in ((-1, 0, 0, 190), (-1, 0, -1, 254), (-2, 0, -1, 7),
                            (3, 9, 0, 8), (4, 9, 0, 7), (5, 9, 0, 8), (5, 9, 1, 100)):
        state.fluids[pos_key(x, y, z)] = FluidCell(x, y, z, "brine", amount, 17)
    for i, diet in enumerate(registry.species):
        for j in range(7):
            key = f"{i}:{j}"
            state.cohorts[key] = PopulationCohort(key, j//2, -4, diet, i * j * 7, 20 + j, z=-(j % 2))
    return Row(state=state, world=world, environment=env, ecology=ecology)


class NatureFallbackTests(unittest.TestCase):
    def test_pipe_failure_keeps_order_and_writes_once(self):
        control, sim = _simulation(), _simulation()
        control.environment.hourly_update(360)
        control.ecology.daily_update()
        client = Mock()
        client.simulation.side_effect = EOFError
        before = sim.environment._flow_fluids
        with nature_batches(sim, client) as stats:
            sim.environment.hourly_update(360)
            sim.ecology.daily_update()
        self.assertEqual(1, stats["errors"])
        self.assertGreater(stats["fallback"], 1)
        self.assertEqual(1, client.simulation.call_count)
        self.assertEqual(control.state.to_dict(), sim.state.to_dict())
        self.assertEqual(control.environment.history.mock_calls, sim.environment.history.mock_calls)
        self.assertEqual(before, sim.environment._flow_fluids)
        self.assertNotIn("_v8_report", vars(sim.environment.weather))

    def test_verifier_rejects_disagreement_before_population_write(self):
        sim = _simulation()
        client = Mock()
        client.simulation.side_effect = lambda _, p, rows, n: (array("i", [0]) * n, 0)
        old = deepcopy(sim.state.cohorts)
        with self.assertRaisesRegex(AssertionError, "cohorts"), nature_batches(sim, client, verify=True):
            sim.ecology.daily_update()
        self.assertEqual(old, sim.state.cohorts)
        self.assertNotIn("_advance_cohorts", vars(sim.ecology))

    def test_other_generator_and_unusual_bounds_keep_python(self):
        client = Mock()
        generator = _generator()
        other = HydrologyGenerator(_generator())
        planner = HydrologyGenerator(generator)
        args = ([0]*9, [0]*9, [13]*9, 3, 3, -7, 110)
        expected = planner._resolve_grid(*args)
        method = HydrologyGenerator._resolve_grid
        with nature_creation(client, generator=generator) as stats:
            self.assertEqual(expected, other._resolve_grid(*args))
            self.assertEqual(expected, planner._resolve_grid(*args))
        self.assertEqual(stats["fallback"], 1)
        client.simulation.assert_not_called()
        self.assertIs(method, HydrologyGenerator._resolve_grid)

    def test_legacy_weather_and_zero_time_do_not_call_worker(self):
        sim = _simulation()
        sim.world.generator.version = 7
        weather = sim.environment.weather
        expected = weather.at(0, -35, 17)
        client = Mock()
        with nature_batches(sim, client):
            self.assertEqual(expected, weather.at(0, -35, 17))
            sim.environment.coarse_advance(360, 359)
        client.simulation.assert_not_called()

    def test_aliases_preserve_python_write_order(self):
        sim = _simulation()
        sim.world.generator.version = 7
        env = sim.environment
        keys = list(sim.state.crops)
        sim.state.soils = dict.fromkeys(keys, SoilState(1, 2, 0))
        client = Mock()
        with nature_batches(sim, client) as stats:
            env._hourly_crops(360, env._crop_inputs(360, 1))
            self.assertEqual(stats["fallback"], 1)
        client.simulation.assert_not_called()
        self.assertEqual(sim.state.soils[keys[0]].nitrogen, 70 - 3*len(keys))


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class NativeNatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(terrain_worker())

    def assertVerified(self, stats, *parts):
        for name in parts:
            self.assertGreater(stats[name], 0)
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual(stats["fallback"] + stats["errors"], 0)

    def test_drainage_full_window_fingerprints_and_legacy(self):
        generator = _generator()
        progress = []
        check = HydrologyGenerator(generator)
        expected = check.prepare_window(-1, 0, -1, 0, persist=False, progress=lambda *args: progress.append(args))
        legacy = HydrologyGenerator(generator, version=1).generate(-3, 2)
        with nature_creation(self.client, verify=True, generator=generator) as stats:
            observed = []
            domains = HydrologyGenerator(generator).prepare_window(
                0, -1, 0, -1, persist=False, progress=lambda *args: observed.append(args))
            old = HydrologyGenerator(generator, version=1).generate(-3, 2)
        self.assertEqual(progress, observed)
        self.assertEqual(expected, domains)
        self.assertEqual(legacy, old)
        self.assertVerified(stats, "hydrology")
        self.assertEqual(2, stats["hydrology"])

    def test_regional_profiles_use_exact_prepared_and_provisional_land(self):
        generator = _generator()

        def prepared(pos):
            return Row(open_water=pos.x % 11 == 0, soil_fertility=75, farmland=pos.y % 101,
                       slope=pos.x % 45, relief=pos.y % 70, flood_risk=pos.x % 66,
                       resources=Row(freshwater=pos.y % 91, timber=pos.x % 98, stone=pos.y % 87),
                       resource_opportunity=65)

        for version, env in ((10, None), (11, None), (11, prepared)):
            world = Row(generator=generator, environment_at=env)
            control = RegionalCivilizationPlanner(world, version)
            expected = [control.profile(x, y) for x, y in ((-4, 0), (-3, 1))]
            planner = RegionalCivilizationPlanner(world, version)
            with nature_creation(self.client, verify=True, generator=generator) as stats:
                result = [planner.profile(x, y) for x, y in ((-3, 1), (-4, 0))]
                self.assertIs(result[1], planner.profile(-4, 0))
            self.assertEqual(expected, result[::-1])
            self.assertVerified(stats, "regional")

    def test_weather_year_transitions_early_slots_and_negative_advection(self):
        sim = _simulation()
        system = sim.environment.weather
        reference = system._v8_report
        seen = set()
        with nature_batches(sim, self.client, verify=True) as stats:
            for i in range(300):
                front = i if i < 4 else i * 23
                climate = _climate(i)
                x, y = -256 + i, 512 - i
                for phase in range(6):
                    slot = front * 6 + phase
                    actual = system._v8_report(slot, x, y, climate)
                    seen.add(actual["kind"])
                    self.assertEqual(reference(slot, x, y, climate), actual)
                    actual.clear()
            self.assertEqual(stats["weather"], 300)
        self.assertVerified(stats, "weather")
        self.assertTrue({"rain", "snow", "fog", "wind", "clear", "cloudy"} <= seen)

    def test_weather_cache_shares_only_identical_climate_terms_and_advected_cells(self):
        sim = _simulation()
        weather = sim.environment.weather
        reference = weather._v8_report
        with nature_batches(sim, self.client, verify=True) as stats:
            for i in range(40):
                climate = Row(precipitation_potential=40000+i, humidity=40000+i, wind_strength=40000+i,
                              continentality=40000+i, mean_temperature=40000+i, maritime_influence=40000+i,
                              prevailing_wind_dx=i, prevailing_wind_dy=-i)
                args = i % 6, 90+i, 123, climate
                self.assertEqual(reference(*args), weather._v8_report(*args))
            self.assertEqual(stats["weather"], 1)
            weather._v8_report(2, 256, 123, climate)
            self.assertEqual(stats["weather"], 2)

    def test_hourly_and_coarse_hazards_and_cohort_bounds(self):
        sim, control = _simulation(), _simulation()
        first_plot = next(iter(sim.state.crops.values()))
        first_cohort = next(iter(sim.state.cohorts.values()))
        with nature_batches(sim, self.client, verify=True) as stats:
            for now, hours in ((360, 0), (420, 0), (480, 1), (1140, 11), (6780, 94), (133200, 300)):
                for side in (control, sim):
                    if hours:
                        side.environment.coarse_advance(now - 60*hours, now)
                    else:
                        side.environment.hourly_update(now)
                    side.ecology.daily_update()
                self.assertEqual(control.state.to_dict(), sim.state.to_dict())
                self.assertEqual(control.environment.history.mock_calls, sim.environment.history.mock_calls)
                self.assertTrue(all(0 <= c.count <= 96 for c in sim.state.cohorts.values()))
                self.assertTrue(all(0 < f.amount <= 255 for f in sim.state.fluids.values()))
                self.assertTrue(all(0 <= c.health <= 100 for c in sim.state.crops.values()))
        self.assertIs(first_plot, next(iter(sim.state.crops.values())))
        self.assertIs(first_cohort, next(iter(sim.state.cohorts.values())))
        self.assertVerified(stats, "weather", "fire", "fluids", "crops", "cohorts")

    def test_hunt_preserves_alert_order_legal_moves_and_signs(self):
        registry = ContentRegistry.load(DATA_DIR)
        terrain = Row(tags=("soil",), passable=True, blocks_sight=False)
        player = WorldPos(-23, 6, 0)

        def scene():
            reads = []

            def tile(pos):
                reads.append(pos)
                tid = "core:forest" if pos.x % 3 == 2 else "core:grass"
                return Row(terrain_id=tid, terrain=terrain)

            world = Row(tile_at=tile, is_passable=lambda pos: (pos.x, pos.y) != (-20, 5))
            state = LivingWorldState()
            for sid, dx, dy in (("core:wolf", 5, 1), ("core:deer", -4, -2)):
                for i in range(3):
                    c = CreatureState(f"{sid}:{i}", sid, player.x + dx, player.y + dy - i,
                                      0, registry.species[sid].max_hp, stamina=120,
                                      alertness=100 if not i or dx > 0 else 0, last_threat_turn=1,
                                      last_need_minute=463)
                    state.creatures[c.uid] = c
            return Row(state=state, hunting=HuntingSystem(state, registry, b"nature", world), reads=reads)

        sim, control = scene(), scene()
        with nature_batches(sim, self.client, verify=True) as stats:
            for turn in range(2, 6):
                args = player, turn, 700 + turn * 60
                self.assertEqual(control.hunting.update_local_ai(*args), sim.hunting.update_local_ai(*args))
                self.assertEqual(control.state.to_dict(), sim.state.to_dict())
                self.assertEqual(control.reads, sim.reads)
            candidates = [(0, 0, False, 20, player), (12, 1, True, 80, player.moved(1, 0)),
                          (12, 1, False, 80, player.moved(0, 1))]
            for kind in ("den", "nest", "holt"):
                self.assertEqual(control.hunting._home_site(kind, candidates), sim.hunting._home_site(kind, candidates))
        self.assertVerified(stats, "movement", "wildlife", "homes")

    def test_wildlife_step_scores_cover_modes_facing_and_missing_targets(self):
        state = LivingWorldState()
        system = HuntingSystem(state, Row(), b"nature", None)
        c = CreatureState("animal", "test", -7, 14, 0, 50)
        state.creatures[c.uid] = c
        player = WorldPos(-6, 13, 0)
        sp = Row(herd_cohesion=72)
        options = [(WorldPos(c.x+dx, c.y+dy), cover, 0, 0)
                   for dx, dy, cover in ((1, 0, 20), (-1, 0, 0), (0, 1, 42), (0, -1, 12))]
        reference = system._step_scores
        with nature_batches(Row(hunting=system), self.client, verify=True) as stats:
            for i in range(2):
                state.player_facing_dx, state.player_facing_dy = -i, i
                c.pack_role = "flank_left" if i else "flank_right"
                system._set_activity_target(c, player.moved(-4, 3) if i else None)
                for mode in ("flee", "wounded_flee", "disengage", "herd_flee", "regroup", "flank",
                             "charge", "seeking_water", "retreat_home", "return_home", "pursue"):
                    c.behavior = mode
                    args = c, sp, player, options
                    self.assertEqual(reference(*args), list(system._step_scores(*args)))
            self.assertLess(stats["movement"], 22)
        self.assertVerified(stats, "movement")

    def test_strategic_backbone_retains_order_constraints_and_exact_plan_reads(self):
        generator = _generator()
        reads = []

        def plan(x, y, *, persist):
            reads.append((x, y, persist))
            return Row(route_value=(31 * x + 197 * y) % 100)

        world = Row(generator=generator, delta_source=None)
        planner = RoutePlanner(world, LivingWorldState(), Row(plan=plan), version=4)
        # Includes co-located settlements, distant disconnected components,
        # ties on either side of zero and several competing capitals.
        towns = [Row(uid=f"town-{i}", region_x=(i % 7) - 3 + 60 * (i // 52),
                     region_y=i % 5 - 2, population=7*i, faction_id=i%3, is_capital=i%8==0)
                 for i in range(97)]
        expected = planner._select_sparse_edges(towns)
        order = list(reads)
        reads.clear()
        with nature_creation(self.client, verify=True, generator=generator) as stats:
            self.assertEqual(expected, planner._select_sparse_edges(reversed(towns)))
        self.assertEqual(order, reads)
        self.assertLessEqual(len(expected), len(towns) - 1 + len(towns)//3)
        self.assertVerified(stats, "routes")
        self.assertEqual(stats["routes"], 2)

    def test_all_discovery_rays_keep_lazy_obstruction_and_order(self):
        from worldseed.sim.engine import Simulation

        origin = WorldPos(-47, -18, 0)
        old_ray = Simulation._sight_offsets

        def probe():
            reads = []

            def tile(pos):
                reads.append(pos)
                return Row(terrain=Row(blocks_sight=pos.x == -49))

            sim = Row(world=Row(tile_at=tile), resources=Row(blocks_sight=lambda p: False),
                      building=Row(blocks_sight=lambda p: False))
            cache = {}
            seen = [pt for pt in Simulation._discovery_offsets(16)
                    if Simulation._visible_from(sim, origin, origin.moved(*pt), cache)]
            return seen, reads

        expected = probe()
        with nature_batches(Row(), self.client, verify=True) as stats:
            self.assertEqual(expected, probe())
            self.assertEqual(stats["discovery"], 1)
        self.assertNotIn((-3, 0), expected[0])
        self.assertIs(old_ray, Simulation._sight_offsets)
        self.assertVerified(stats, "discovery")
