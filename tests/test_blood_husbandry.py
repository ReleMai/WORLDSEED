"""Conservation, observability and native parity of fields and realized wildlife."""
from array import array
from copy import deepcopy
from dataclasses import replace
import sys
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock

from tools.blood_terrain.husbandry import husbandry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.clock import GameClock
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.combat import CombatSystem
from worldseed.systems.cultivation import growth_stage, irrigate_plot, sow, water_capacity
from worldseed.systems.ecology import EcologySystem
from worldseed.systems.environment import EnvironmentSystem
from worldseed.systems.field_cycle import demand, grow
from worldseed.systems.state import CreatureState, CropPlot, LivingWorldState, PopulationCohort, SoilState, pos_key
from worldseed.ui.farming import plot_report
from worldseed.ui.screens import ecology_screen


def _systems(registry, state=None):
    state = state or LivingWorldState()
    env = EnvironmentSystem(state, registry, b"farms", None)
    return Row(state=state, registry=registry, environment=env, ecology=EcologySystem(state, registry, b"wildlife"),
               clock=GameClock(0), player_pos=WorldPos(0, 0, 0), player_skill=lambda _: 3)


def _animals(sim, x, count, species="core:deer", habitat=100, z=0):
    key = f"{x},0,{z}:{species}"
    animal = PopulationCohort(key, x, 0, species, count, z=z, habitat=habitat)
    sim.state.cohorts[key] = animal
    return animal


def _beds(registry):
    sim = _systems(registry)
    for i, crop in enumerate(registry.crops.values()):
        for j in range(5):
            key = pos_key(i, j, 0)
            start = crop.growth_hours * 4 * (0, 15, 50, 72, 100)[j] // 100
            sim.state.crops[key] = CropPlot(crop.id, i, j, 0, 0, start, j*25, 35+i*7, j == 4, 9*i)
            if (i + j) % 7:
                sim.state.soils[key] = SoilState(i, j, 0, 85-i*7, 40, 60, 70, 8*i, root_water=i*3)
        sim.state.soils[pos_key(i, 5, 0)] = SoilState(i, 5, 0, 55, 15, 80, 15, 8*i, root_water=10)
    for x in range(-2, 4):
        for i, species in enumerate(("core:deer", "core:wolf", "core:rabbit", "core:boar")):
            count = registry.species[species].carrying_capacity * ((5*x + 2*i) % 12) // 10
            c = _animals(sim, x, count, species, habitat=85)
            c.stored_energy = 18 + 13*i
            c.disease = 20 + 17*i
        _animals(sim, x, 42, "core:cave_grazer", 80, z=-1)
    return sim


def _habitats(registry):
    """Controlled prey and predator mix. Uses real species rates and no generated terrain."""
    sim = _systems(registry)
    biomes = ("forest", "forest", "grass", "grass", "scrub", "forest", "wetland", "wetland",
              "riverbank", "tundra", "shore", "underground", "underground")
    for x, terrain in enumerate(biomes):
        for sid, sp in registry.species.items():
            if terrain in sp.habitats:
                _animals(sim, x, max(2, sp.carrying_capacity*40//100), sid,
                         habitat=85, z=-1 if terrain == "underground" else 0)
    return sim


class HusbandryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_stage_boundaries_limiting_inputs_and_ripe_hold(self):
        for crop in self.registry.crops.values():
            bed = CropPlot(crop.id, 0, 0, 0, 0)
            soil = SoilState(0, 0, 0)
            stages = set()
            for h in range(1, 301):
                stage = growth_stage(crop, bed)
                stages.add(stage)
                if bed.mature:
                    break
                # Irrigation replaces exactly what the current stage transpires.
                bed.moisture += demand(crop, stage)[0]
                grow(bed, crop, soil, [0], True, True, 1, h)
            self.assertEqual(stages, set(range(5)), crop.id)
            self.assertEqual(bed.growth, 4*crop.growth_hours)
            before = deepcopy((bed, soil))
            grow(bed, crop, soil, [0]*24, False, False, 8760, 8760)
            self.assertEqual(before, (bed, soil))
            self.assertGreaterEqual(min(soil.nitrogen, soil.phosphorus, soil.potassium), 0)

    def test_one_paid_watering_reaches_only_driest_neighbor_then_finite_root_store(self):
        state = LivingWorldState()
        def bed(x, y, moisture, mature=False):
            plot = CropPlot("core:beans", x, y, 0, 0, moisture=moisture, mature=mature)
            state.crops[pos_key(x, y, 0)] = plot
            return plot
        plot, side, diagonal, ripe = bed(0, 0, 80), bed(-1, 0, 45), bed(1, 1, 0), bed(0, 1, 0, True)
        soil = state.soils["0,0,0"] = SoilState(0, 0, 0)
        self.assertEqual(irrigate_plot(state, plot, 35), (10, 20))
        self.assertEqual((plot.moisture, side.moisture, diagonal.moisture, ripe.moisture), (85, 55, 0, 0))
        self.assertEqual(sum(c.moisture for c in state.crops.values()) + soil.root_water, 80+45+35)
        self.assertLessEqual(soil.root_water, water_capacity(soil.organic))
        plot.moisture = 24
        grow(plot, self.registry.crops["core:beans"], soil, [0], True, True, 1, 1)
        self.assertEqual((plot.moisture, soil.root_water), (35, 5))

    def test_same_family_rotation_legume_fixation_and_fallow_recovery(self):
        sim = _systems(self.registry)
        soil = sim.state.soils["0,0,0"] = SoilState(0, 0, 0, 20, 65, 60, disease_pressure=18,
                                                 last_crop_id="core:wheat")
        def plant(name):
            return sow(sim.state, self.registry.crops["core:" + name], sim.player_pos, 0, crops=self.registry.crops)
        self.assertEqual(plant("wheat").disease, 36)
        self.assertEqual(plant("barley").disease, 27)
        beans = plant("beans")
        self.assertEqual(beans.disease, 10)
        beans.growth = 60
        grow(beans, self.registry.crops["core:beans"], soil, [0], True, True, 1, 6)
        self.assertEqual((soil.nitrogen, soil.phosphorus, soil.potassium), (21, 61, 57))
        before = sim.state.to_dict()
        self.assertIn("Stage 2 of 5", plot_report(sim))
        self.assertEqual(before, sim.state.to_dict())
        sim.state.crops.clear()
        sim.environment.daily_update(1440)
        self.assertEqual((soil.nitrogen, soil.disease_pressure, soil.organic), (23, 8, 49))
        for day in range(1, 200):
            sim.environment.daily_update(day*1440)
        self.assertEqual((soil.nitrogen, soil.phosphorus, soil.potassium, soil.disease_pressure), (70, 70, 70, 0))

    def test_coarse_and_hourly_share_six_hour_charge_boundaries(self):
        sim = _systems(self.registry)
        plot = sow(sim.state, self.registry.crops["core:beans"], sim.player_pos, 0)
        plot.growth = 37
        clone = _systems(self.registry, deepcopy(sim.state))
        for env in (sim.environment, clone.environment):
            env.weather.at = lambda minute, x, y: {"rain": minute//60 % 4, "temp_delta": 0}
            env._crop_temperature = lambda *_: 52
        sim.environment.coarse_advance(120, 1500)
        for minute in range(180, 1501, 60):
            clone.environment.hourly_update(minute)
        self.assertEqual(sim.state.to_dict(), clone.state.to_dict())

    def test_dispersal_conserves_counts_and_uses_only_surveyed_same_layer_habitat(self):
        deer = replace(self.registry.species["core:deer"], reproduction=0, mortality=0)
        registry = Row(species={deer.id: deer})
        sim = _systems(registry)
        src = _animals(sim, 0, 84)
        good = _animals(sim, 1, 0)
        other = _animals(sim, 2, 0)
        barren = _animals(sim, -1, 0, habitat=0)
        below = _animals(sim, 1, 0, z=-1)
        reversed_state = deepcopy(sim.state)
        reversed_state.cohorts = dict(reversed(reversed_state.cohorts.items()))
        clone = _systems(registry, reversed_state)
        for side in (sim, clone):
            side.ecology.daily_update(1440)
        self.assertEqual((src.count, good.count, other.count, barren.count, below.count), (77, 7, 0, 0, 0))
        self.assertEqual(sim.state.to_dict(), clone.state.to_dict())
        for day in range(2, 100):
            sim.ecology.daily_update(day*1440)
        self.assertEqual(sum(c.count for c in sim.state.cohorts.values()), 84)
        self.assertEqual(len(sim.state.cohorts), 5)

    def test_small_herds_reproduce_and_predators_depend_on_real_prey(self):
        sim = _systems(self.registry)
        herd = _animals(sim, 0, 4, "core:rabbit")
        hungry = _animals(sim, -2, 5, "core:wolf")
        fed = _animals(sim, 2, 5, "core:wolf")
        _animals(sim, 2, 80)
        for day in range(1, 15):
            sim.ecology.daily_update(day*1440)
        self.assertGreater(herd.count, 4)
        self.assertGreater(fed.stored_energy, hungry.stored_energy)
        self.assertGreater(fed.mean_health, hungry.mean_health)
        # Named survivors are a floor, not new births.
        keeper = CreatureState("marked", hungry.species_id, 0, 0, 0, 20, notable=True, cohort_key=hungry.key)
        sim.state.creatures[keeper.uid] = keeper
        for day in range(15, 120):
            sim.ecology.daily_update(day*1440)
        self.assertGreaterEqual(hungry.count, 1)
        self.assertIs(sim.state.creatures[keeper.uid], keeper)
        self.assertTrue(all(0 <= c.disease <= 100 and 0 <= c.stored_energy <= 100 for c in sim.state.cohorts.values()))

    def test_wildlife_report_is_local_discovery_filtered_and_observational(self):
        sim = _systems(self.registry)
        _animals(sim, 0, 88).stored_energy = 15
        _animals(sim, 0, 12, "core:wolf")
        _animals(sim, 2, 13, "core:elk")
        sim.known_species_ids = lambda: {"core:deer", "core:elk"}
        sim.known_creature_ids = set
        sim.hunting = Row(nearby_homes=lambda *_: [], nearby_signs=lambda *_: [])
        before = sim.state.to_dict()
        self.assertNotIn("hungry", ecology_screen(sim))
        sim.player_skill = lambda _: 8
        report = ecology_screen(sim, width=None)
        self.assertIn("hungry", report)
        self.assertIn("Crowded habitat", report)
        self.assertNotIn(self.registry.species["core:wolf"].name, report)
        self.assertNotIn(self.registry.species["core:elk"].name, report)
        self.assertEqual(before, sim.state.to_dict())

    def test_marginal_habitat_uses_the_same_local_limit_to_spawn_and_prune(self):
        rabbit = self.registry.species["core:rabbit"]
        marginal = rabbit.carrying_capacity * 12 // 100
        self.assertLess(marginal, rabbit.carrying_capacity // 5)
        for habitat, count, expected in ((12, marginal, min(4, rabbit.group_max)),
                                         (-1, marginal, 0), (-1, rabbit.carrying_capacity // 5, 1)):
            with self.subTest(habitat=habitat, count=count):
                sim = _systems(Row(species={rabbit.id: rabbit}))
                cohort = _animals(sim, 0, count, rabbit.id, habitat=habitat)
                sim.ecology.materialize_near(sim.player_pos)
                self.assertEqual(len(sim.state.creatures), expected)
                sim.ecology.reconcile_materialized()
                self.assertEqual(len(sim.state.creatures), expected)
                self.assertEqual(cohort.count, count)

    def _hunt_scene(self):
        deer = replace(self.registry.species["core:deer"], reproduction=0, mortality=1000)
        sim = _systems(Row(species={deer.id: deer}, items=self.registry.items))
        cohort = _animals(sim, 0, 4)
        for slot in range(4):
            uid = f"wild:0:0:0:core:deer:{slot}"
            sim.state.creatures[uid] = CreatureState(uid, deer.id, slot, 0, 0, deer.max_hp, cohort_key=cohort.key)
        ordinary, injured, wounded, struck = sim.state.creatures.values()
        injured.hp -= 1
        wounded.wounds.append({"part": "torso", "severity": 10})
        struck.embedded_projectiles.append({"item_id": "core:wood_arrow"})
        return sim, cohort, ordinary, injured, wounded, struck

    def test_daily_mortality_and_pruning_preserve_injuries_and_embedded_gear(self):
        sim, cohort, ordinary, injured, wounded, struck = self._hunt_scene()
        sim.ecology.daily_update(1440)
        sim.ecology.dematerialize_far(WorldPos(10000, 10000, -1))
        self.assertNotIn(ordinary.uid, sim.state.creatures)
        self.assertEqual(len(sim.state.creatures), cohort.count)
        self.assertEqual(cohort.count, 3)
        for survivor in (injured, wounded, struck):
            self.assertIs(sim.state.creatures[survivor.uid], survivor)
        self.assertEqual(struck.embedded_projectiles, [{"item_id": "core:wood_arrow"}])
        struck.hp = 0
        combat = CombatSystem(sim.state, sim.registry, b"physical")
        self.assertEqual(combat.tick_wounds(), [struck.uid])
        self.assertEqual(combat.tick_wounds(), [])
        sim.ecology.daily_update(2880)
        self.assertEqual(cohort.count, 2)
        self.assertEqual(len(sim.state.creatures), 2)
        self.assertEqual(len(sim.state.carcasses), 1)
        self.assertEqual(next(iter(sim.state.carcasses.values())).embedded_items, {"core:wood_arrow": 1})

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_native_mortality_protects_the_same_hunt_survivors(self):
        sim, cohort, *_ = self._hunt_scene()
        control, *_ = self._hunt_scene()
        with terrain_worker() as client, husbandry_batches(sim, client, verify=True) as stats:
            for side in (sim, control):
                side.ecology.daily_update(1440)
        self.assertEqual(sim.state.to_dict(), control.state.to_dict())
        self.assertEqual((stats["verified"], stats["fallback"], cohort.count), (1, 0, 3))

    def test_ten_year_mixed_habitats_preserve_viable_prey_and_predators(self):
        sim = _habitats(self.registry)
        surveyed = set(sim.state.cohorts)
        species = {c.species_id for c in sim.state.cohorts.values()}
        for day in range(1, 1201):
            sim.ecology.daily_update(day * 1440)
            if day % 120 == 0:
                self.assertEqual(surveyed, set(sim.state.cohorts))
                self.assertEqual(species, {c.species_id for c in sim.state.cohorts.values() if c.count})
                for c in sim.state.cohorts.values():
                    self.assertTrue(0 <= c.count <= 2 * self.registry.species[c.species_id].carrying_capacity)

    def test_save_defaults_round_trip_and_reject_corrupt_reserves(self):
        sim = _beds(self.registry)
        sim.ecology.daily_update(1440)
        raw = sim.state.to_dict()
        self.assertEqual(raw, LivingWorldState.from_dict(raw).to_dict())
        self.assertFalse(validate_sim_state(raw))
        soil = next(iter(raw["soils"].values()))
        cohort = next(iter(raw["cohorts"].values()))
        soil["root_water"] = 61
        cohort["birth_remainder"] = 1000
        cohort["habitat"] = 101
        self.assertEqual(len(validate_sim_state(raw)), 3)
        del soil["root_water"]
        for key in ("birth_remainder", "death_remainder", "habitat"):
            del cohort[key]
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(next(iter(restored.soils.values())).root_water, 0)
        self.assertEqual(next(iter(restored.cohorts.values())).habitat, -1)

    def test_new_save_values_require_real_integers_without_coercion(self):
        sim = _systems(self.registry)
        sim.state.soils["0,0,0"] = SoilState(0, 0, 0)
        cohort = _animals(sim, 0, 3)
        raw = sim.state.to_dict()
        for value in (None, False, True, "1", "bad", 1.0, [], {}):
            with self.subTest(value=value):
                raw["soils"]["0,0,0"]["root_water"] = value
                for key in ("birth_remainder", "death_remainder", "habitat"):
                    raw["cohorts"][cohort.key][key] = value
                issues = validate_sim_state(raw)
                self.assertEqual(len(issues), 4, issues)

    def test_invalid_last_word_cannot_partially_overwrite_a_field(self):
        def malformed(symbol, header, rows, size):
            reply = array("i", [0]) * size
            reply[-1] = -1
            return reply, 0
        client = Mock()
        client.simulation.side_effect = malformed
        sim, control = _beds(self.registry), _beds(self.registry)
        with husbandry_batches(sim, client) as stats:
            sim.environment.hourly_update(360)
        control.environment.hourly_update(360)
        self.assertEqual(sim.state.to_dict(), control.state.to_dict())
        self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))

    def test_verification_rejects_before_mutation_and_pipe_failure_falls_back_once(self):
        sim = _beds(self.registry)
        original = sim.state.to_dict()
        client = Mock()
        client.simulation.side_effect = lambda _, p, rows, n: (array("i", [0]) * n, 0)
        with self.assertRaisesRegex(AssertionError, "crops"), husbandry_batches(sim, client, verify=True):
            sim.environment.hourly_update(360)
        self.assertEqual(sim.state.to_dict(), original)
        client = Mock()
        client.simulation.side_effect = EOFError
        control = _beds(self.registry)
        with husbandry_batches(sim, client) as stats:
            for side in (sim, control):
                side.environment.hourly_update(360)
                side.environment.daily_update(1440)
                side.ecology.daily_update(1440)
        self.assertEqual(sim.state.to_dict(), control.state.to_dict())
        self.assertEqual((stats["errors"], stats["fallback"], client.simulation.call_count), (1, 3, 1))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_interleaved_shared_responses_preserve_independent_soil_and_water(self):
        sim = _systems(self.registry)
        crop = self.registry.crops["core:beans"]
        rows = []
        for i in range(36):
            soil = SoilState(i,0,0,subsoil_water=60,subsoil_capacity=130) if i%3 else None
            if i%3 == 2:
                soil = SoilState(i,0,0)
            rows.append((CropPlot(crop.id,i,0,0,0),crop,soil,[0,4],True,True))
        expected = deepcopy(rows)
        sim.environment._grow_plots(360,2,expected)
        with terrain_worker() as client:
            traced = Mock(wraps=client)
            with husbandry_batches(sim,traced,verify=True) as stats:
                sim.environment._grow_plots(360,2,rows)
            self.assertEqual(traced.simulation.call_args.args[-1],3*15)
            self.assertEqual(stats["verified"],1)
        self.assertEqual(rows,expected)
        self.assertIsNot(rows[1][2],rows[4][2])

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_real_dll_full_year_matches_python_exactly(self):
        control, sim = _beds(self.registry), _beds(self.registry)
        with terrain_worker() as client, husbandry_batches(sim, client, verify=True) as stats:
            for side in (control, sim):
                for hour in range(1, 22):
                    side.environment.hourly_update(hour * 60)
                side.environment.coarse_advance(1260, 1440)
            for day in range(1, 121):
                for side in (control, sim):
                    if day > 1:
                        side.environment.coarse_advance(1440*(day-1), 1440*day)
                    side.environment.daily_update(1440*day)
                    side.ecology.daily_update(1440*day)
                self.assertEqual(sim.state.to_dict(), control.state.to_dict(), day)
        self.assertEqual(stats["errors"] + stats["fallback"], 0)
        self.assertEqual(stats["verified"], stats["batches"])
        self.assertEqual((stats["crops"], stats["soils"], stats["cohorts"]), (141, 120, 120))

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
    def test_real_dll_ten_year_mixed_habitat_balance_and_parity(self):
        sim = _habitats(self.registry)
        control = _habitats(self.registry)
        with terrain_worker() as client, husbandry_batches(sim, client, verify=True) as stats:
            for day in range(1, 1201):
                control.ecology.daily_update(day * 1440)
                sim.ecology.daily_update(day * 1440)
                if day % 120 == 0:
                    self.assertEqual(sim.state.to_dict(), control.state.to_dict(), day)
        self.assertEqual(stats["errors"] + stats["fallback"], 0)
        self.assertEqual((stats["verified"], stats["cohorts"]), (1200, 1200))
