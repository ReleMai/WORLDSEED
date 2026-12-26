"""Weather, moisture, cover, illness, and fire share the simulation clock."""
from copy import deepcopy
from dataclasses import asdict
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_dev65_weather import ClimateGenerator
from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.database import WorldDatabase
from worldseed.sim.commands import CookMealCommand, CraftCommand, DiscoveryPotCommand
from worldseed.systems.environment import WeatherSystem
from worldseed.systems.recovery import advance_vitals, thermal_conditions
from worldseed.systems.state import CropPlot, DiseaseState, FireCell, RoofState, StructureInstance, pos_key
from worldseed.systems.weather_exposure import fire_spread_chance, surface_conditions
from worldseed.ui.screens import health_screen


class WeatherPatternTests(unittest.TestCase):
    def sample(self, slot, *, rain=0, wind=20, humidity=80, temperature=36000, previous=()):
        climate = SimpleNamespace(mean_temperature=temperature, continentality=50000)
        weather = dict(cloud_cover=25, wind_speed=wind, rain=rain, humidity=humidity,
                       temp_delta=0, fog=0, kind="rain" if rain else "clear", visibility=8)
        surface_conditions(slot, climate, weather, [rain, *previous])
        return weather

    def test_dawn_fog_responds_to_moisture_sun_and_wind(self):
        dawn = self.sample(2, previous=(5,))
        self.assertEqual(dawn["kind"], "fog")
        self.assertLess(dawn["visibility"], 8)
        self.assertGreater(dawn["fog"], self.sample(2)["fog"])
        self.assertGreater(dawn["fog"], self.sample(2, wind=90, previous=(5,))["fog"])
        midday = self.sample(6, previous=(5,))
        self.assertLess(midday["fog"], dawn["fog"])
        self.assertGreater(midday["temp_c"], dawn["temp_c"])
        self.assertLess(midday["wetness"], dawn["wetness"])

    def test_breezy_inland_dawns_get_occasional_fog_and_wet_coasts_more(self):
        def foggy_dawns(precipitation, humidity, sea):
            gen = ClimateGenerator(precipitation=precipitation, humidity=humidity)
            gen.climate.wind_strength = 32500
            gen.climate.maritime_influence = sea
            weather = WeatherSystem(b"front-edges", gen)
            return sum(weather.at(day*1440 + 300, 0, 0)["kind"] == "fog" for day in range(120))
        inland = foggy_dawns(27000, 26500, 28200)
        coast = foggy_dawns(65535, 61000, 49400)
        self.assertGreater(inland, 0)
        self.assertGreater(coast, inland)
        self.assertLess(coast, 100)

    def test_freezing_front_respects_seasons_and_retains_precipitation_amount(self):
        winter = self.sample(105 * 12 + 2, rain=5)
        summer = self.sample(45 * 12 + 7, rain=5)
        self.assertLessEqual(winter["temp_c"], 0)
        self.assertEqual((winter["kind"], winter["snow"]), ("snow", winter["rain"]))
        self.assertEqual((summer["kind"], summer["snow"]), ("rain", 0))
        self.assertGreater(summer["temp_c"], winter["temp_c"])

    def test_clouds_lead_a_real_front_then_ground_dries_without_a_tile_ledger(self):
        generator = ClimateGenerator(precipitation=58000, humidity=52000)
        weather = WeatherSystem(b"front-edges", generator)
        # Find an isolated wet front bookended by dry fronts.
        for slot in range(6, 600, 6):
            rows = [weather.at((slot+i)*120, 0, 0) for i in (-1,0,5,6,11)]
            if [bool(w["rain"]) for w in rows] == [False, True, True, False, False]:
                break
        else:
            self.fail("No isolated rain front in fixture")
        self.assertGreaterEqual(rows[0]["cloud_cover"], 70)
        self.assertGreaterEqual(rows[3]["cloud_cover"], 70)
        self.assertGreater(rows[3]["wetness"], 0)
        self.assertEqual(rows[4]["wetness"], 0)
        self.assertLessEqual(len(weather._sample_cache), weather.MAX_CACHED_SAMPLES)


class WeatherExposureTests(unittest.TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        self.p = self.sim.player_pos
        self.v = self.sim.entities.get(self.sim.player_id, Vitals)
        self.key = pos_key(self.p.x, self.p.y, self.p.z)
        self.cell = (self.p.x, self.p.y, self.p.z)
        self.rain = dict(rain=6, wetness=90, wind_speed=70, wind_dx=1024,
                         temp_c=2, temp_delta=0, humidity=93)
        self.clear = dict(rain=0, wetness=0, wind_speed=0, temp_c=10, temp_delta=0)

    def cover(self):
        self.sim.state.roofs[self.key] = RoofState("core:wood_roof", *self.cell)

    def test_ten_minute_wetting_is_partition_independent_and_shelter_drains(self):
        sim = self.sim
        with patch.object(sim.environment.weather, "at", return_value=self.rain):
            advance_vitals(sim, self.v, 480, 489, {})
            self.assertEqual(self.v.wetness, 0)
            advance_vitals(sim, self.v, 489, 490, {})
            self.assertGreater(self.v.wetness, 0)
            advance_vitals(sim, self.v, 490, 600, {})
            self.assertEqual(self.v.wetness, 100)
            self.assertGreater(thermal_conditions(sim).chill, 0)
            wet = deepcopy(self.v)
            sim.entities.add(sim.player_id, Vitals())
            other = sim.entities.get(sim.player_id, Vitals)
            for minute in range(480,600):
                advance_vitals(sim, other, minute, minute+1, {})
            self.assertEqual(wet, other)
            self.cover()
            advance_vitals(sim, other, 600, 630, {})
            self.assertLess(other.wetness, 100)
            dry = 100 - other.wetness
            sim.state.structures[self.key] = StructureInstance("core:campfire", *self.cell)
            advance_vitals(sim, other, 630, 660, {})
            self.assertGreater(100-other.wetness, dry*2)

    def test_cold_drift_and_insulation_respond_to_wetness_and_wind(self):
        sim = self.sim
        base = -25 + sim.world.generator.sample_fields(self.p).temperature*65//65535
        sim.state.player_equipment["head"] = "core:leather_hood"
        weather = dict(self.rain, temp_delta=3-base)
        dry = thermal_conditions(sim, weather=weather)
        self.v.wetness = 100
        wet = thermal_conditions(sim, weather=weather)
        calm = thermal_conditions(sim, weather=dict(weather, wind_speed=0))
        self.assertLess(wet.drift, dry.drift)
        self.assertLess(calm.chill, wet.chill)
        self.assertLessEqual(wet.drift, calm.drift)
        self.v.body_temp = 19
        with patch.object(sim.environment.weather, "at", return_value=weather):
            advance_vitals(sim, self.v, 480, 540, {})
        self.assertEqual(self.v.hp, self.v.max_hp-1)
        self.assertEqual(sim.state.player_combat_log[-1]["source"], "Hypothermia")

    def test_swimming_wading_and_dry_bridges(self):
        sim = self.sim
        for mode, expected in (("dry", 0), ("wading", 35), ("swimming", 100)):
            self.v.wetness = 0
            with patch("worldseed.systems.swimming.exposure", return_value=SimpleNamespace(mode=mode)):
                advance_vitals(sim, self.v, 481, 482, {})
            self.assertEqual(self.v.wetness, expected)

    def test_rain_can_soak_a_wading_player_and_an_indoor_rest_drains(self):
        sim = self.sim
        with patch.object(sim.environment.weather, "at", return_value=self.rain):
            with patch("worldseed.systems.swimming.exposure", return_value=SimpleNamespace(mode="wading")):
                advance_vitals(sim, self.v, 480, 530, {})
                self.assertEqual(self.v.wetness, 100)
            with patch.object(sim.interiors, "player_presence", return_value=object()):
                advance_vitals(sim, self.v, 530, 550, {})
                self.assertTrue(thermal_conditions(sim).covered)
                self.assertLess(self.v.wetness, 100)

    def test_stations_cannot_cook_or_give_warmth_in_a_downpour_unless_covered(self):
        sim = self.sim
        sim.state.structures[self.key] = StructureInstance("core:campfire", *self.cell)
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.add("core:clean_water", 1)
        inv.add("core:clay_pot", 1)
        inv.add("core:raw_game_meat", 2)
        cmd = CookMealCommand(sim.player_id, "core:stew", ("core:raw_game_meat",)*2)
        with patch.object(sim.environment.weather, "at", return_value=self.rain):
            before = dict(inv.items)
            self.assertNotIn("core:campfire", sim._player_station_ids())
            self.assertEqual(sim.building.environmental_bonuses(self.p)["warmth"], 0)
            self.assertEqual(sim._cook(cmd), 0)
            self.assertIn("Fire out", sim.log[-1].message)
            self.assertEqual(inv.items, before)
            self.cover()
            self.assertIn("core:campfire", sim._player_station_ids())
            self.assertGreater(sim.building.environmental_bonuses(self.p)["warmth"], 0)
            self.assertGreater(sim._cook(cmd), 0)

    def test_unusable_fire_is_explained_in_both_cooking_views_without_spending_time(self):
        from tests.test_meal_ui import Keys
        from worldseed.app import _cooking_menu
        sim = self.sim
        sim.state.structures[self.key] = StructureInstance("core:campfire", *self.cell)
        ctx = SimpleNamespace(sim=sim, registry=sim.registry, player_id=sim.player_id, entities=sim.entities)
        menu = Keys("1", "ESC", "ESC", size=(64, 18))
        before = sim.clock.minute, deepcopy(sim.state.to_dict())
        with patch.object(sim.environment.weather, "at", return_value=self.rain):
            _cooking_menu(ctx, menu)
        self.assertEqual(menu.frames[0], menu.frames[-1])
        for frame in menu.frames[:2]:
            self.assertIn("Fire out", frame)
            self.assertIn("roof", frame)
            self.assertLessEqual(max(map(len, frame.splitlines())), 64)
        self.assertEqual((sim.clock.minute, sim.state.to_dict()), before)

    def test_workbench_order_rechecks_fire_and_spends_only_once_after_cover(self):
        from worldseed.app import _recipe_ui_data
        from worldseed.ui.crafting_browser import _first_blocker
        sim = self.sim
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.items.clear()
        inv.add('core:meat', 1)
        recipe = sim.registry.recipes['core:cooked_meat']
        sim.state.player_discovered_recipes = [recipe.id]
        sim.state.structures[self.key] = StructureInstance(recipe.station, *self.cell)
        cmd = CraftCommand(sim.player_id, recipe.id)
        def quote():
            return _recipe_ui_data(sim.registry, sim, inv, [recipe])['recipes'][recipe.id]
        with patch.object(sim, '_ensure_nearby_world'), patch.object(
                sim.environment.weather, 'at', return_value=self.rain):
            before = sim.clock.minute, sim.turn, dict(inv.items)
            self.assertIn('Fire out', _first_blocker(quote()))
            self.assertFalse(quote()['ready'])
            sim.execute(cmd)
            self.assertIn('roof', sim.log[-1].message)
            self.assertEqual((sim.clock.minute, sim.turn, inv.items), before)
            self.cover()
            self.assertTrue(quote()['ready'])
            sim.execute(cmd)
            self.assertGreater(sim.clock.minute, before[0])
            self.assertEqual(inv.items, {'core:cooked_meat': 1})

    def test_discovery_clue_explains_doused_station_without_spending_sample(self):
        from worldseed.ui.discovery import discovery_data, experiment_message
        sim = self.sim
        inv = sim.entities.get(sim.player_id, Inventory)
        inv.items.clear()
        inv.add('core:meat', 1)
        sim.state.player_crafting_discovery_enabled = True
        sim.state.player_crafting_hints = [dict(recipe_id='core:cooked_meat',
            station_id='core:campfire', item_id='core:meat')]
        sample = ('core:meat',)
        with patch.object(sim, '_ensure_nearby_world'), patch.object(
                sim.environment.weather, 'at', return_value=self.rain):
            def hint():
                data = discovery_data(sim, sim.registry, inv, sample, sim._player_station_ids(), '')
                return experiment_message(data)
            self.assertNotIn('Fire out', hint())
            sim.state.structures[self.key] = StructureInstance('core:campfire', *self.cell)
            # The same sample can still teach a butcher-table clue in the field.
            self.assertIn('Try this mix', hint())
            sim.state.player_discovered_recipes = ['core:craft_minced_game']
            before = sim.clock.minute, sim.turn, dict(inv.items), sim.state.player_crafting_experiments
            self.assertIn('Fire out', hint())
            sim.execute(DiscoveryPotCommand(sim.player_id, sample, 'core:campfire'))
            self.assertIn('Fire out', sim.log[-1].message)
            self.assertEqual((sim.clock.minute, sim.turn, inv.items,
                              sim.state.player_crafting_experiments), before)
            self.assertNotIn('core:cooked_meat', sim.state.player_discovered_recipes)
            self.cover()
            self.assertNotIn('Fire out', hint())

    def test_doused_fire_cannot_damage_or_spread_and_wind_matters(self):
        sim = self.sim
        wall = StructureInstance("core:wood_wall", *self.cell)
        sim.state.structures[self.key] = wall
        sim.state.fires[self.key] = FireCell(*self.cell, 15, 90)
        with patch.object(sim.environment.weather, "at", return_value=self.rain):
            sim.environment._spread_fire(60)
            self.assertFalse(sim.state.fires)
            self.assertEqual(wall.condition, 100)
            self.cover()
            sim.state.fires[self.key] = FireCell(*self.cell, 15, 90)
            sim.environment._spread_fire(120)
            self.assertEqual(sim.state.fires[self.key].intensity, 13)
            self.assertLess(wall.condition, 100)
        wind = dict(self.clear, wind_speed=80, wind_dx=1024)
        downwind = fire_spread_chance(90, wind, 1, 0)
        self.assertGreater(downwind, fire_spread_chance(90, wind, -1, 0))
        self.assertGreater(downwind, fire_spread_chance(90, dict(wind, wetness=85), 1, 0))

    def test_shower_within_offline_block_reaches_field_and_extinguishes_weak_fire(self):
        sim = self.sim
        state = sim.state
        plot = state.crops[self.key] = CropPlot("core:wheat", *self.cell, 0, moisture=40)
        state.fires[self.key] = FireCell(*self.cell, 15, 90)
        def shower(minute, *_):
            return self.rain if minute == 60 else self.clear
        with patch.object(sim.environment.weather, "at", side_effect=shower):
            sim.environment.coarse_advance(0, 180)
            expected = plot.moisture
            self.assertFalse(state.fires)
            plot.moisture = 40
            for minute in (60,120,180):
                sim.environment.hourly_update(minute)
            self.assertEqual(plot.moisture, expected)
            self.cover()
            plot.moisture = 40
            sim.environment.coarse_advance(0,180)
            self.assertEqual(expected-plot.moisture, 18)

    def test_rain_alone_does_not_invent_infection_and_chill_requires_airborne_source(self):
        sim = self.sim
        self.v.wetness = 100
        self.v.body_temp = 20
        disease = sim.disease
        self.assertFalse(disease.local_player_exposure(self.p, 600, self.v))
        self.assertFalse(sim.state.player_infections)
        self.assertEqual(disease.chill_stress(self.v, sim.registry.diseases["core:grey_flux"]), 0)
        sim.state.settlements["t"] = SimpleNamespace(name="Town", x=self.p.x, y=self.p.y, population=100)
        sim.state.diseases["d"] = DiseaseState("core:red_fever", 0, 0, 50, 58, 68, settlement_id="t")
        with patch("worldseed.systems.disease.hash_u64", return_value=40):
            self.assertFalse(disease.local_player_exposure(self.p, 600, Vitals()))
            self.assertEqual(disease.local_player_exposure(self.p, 600, self.v), ["core:red_fever"])
            uid, = sim.state.player_infections
            disease.tick_player(600+36*60, self.v)
            sick = sim.state.infections[uid].severity
            disease.tick_player(600+36*60, Vitals())
            self.assertGreater(sick, sim.state.infections[uid].severity)

    def test_status_read_is_observational_and_wetness_survives_sqlite(self):
        sim = self.sim
        self.v.wetness = 72
        self.v.body_temp = 32
        before = deepcopy(sim.state.to_dict()), asdict(self.v)
        status = health_screen(sim, 68)
        self.assertIn("Wetness 72%", status)
        self.assertIn("airborne", status)
        self.assertEqual((sim.state.to_dict(), asdict(self.v)), before)
        def save(v):
            self.db.save_state(turn=0, tile_deltas={}, player_id=sim.player_id, position=self.p,
                               inventory={}, vitals=v, sim_state=sim.state.to_dict())
        save({"body_temp": 32})
        self.assertEqual(Vitals(**self.db.load_component(sim.player_id, "Vitals")).wetness, 0)
        self.assertEqual(self.db.verify(), [])
        save(dict(wetness=101))
        self.assertTrue(any("wetness" in issue for issue in self.db.verify()))
        save(asdict(self.v))
        self.db.close()
        loaded = WorldDatabase.open(self.db.path)
        self.addCleanup(loaded.close)
        self.assertEqual(Vitals(**loaded.load_component(sim.player_id, "Vitals")), self.v)
        self.assertEqual(loaded.verify(), [])
