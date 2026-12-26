"""Survival menus, committed actions and reloads use the same local conditions."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_access import finish_cabin, reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed.app import _action_palette, _rest_menu
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import (
    CollectWaterCommand, CookMealCommand, DrinkCommand, DropCommand, PickupCommand, RestCommand,
)
from worldseed.systems.homestead_blueprints import door_uid
from worldseed.systems.recovery import rest_conditions, thermal_conditions
from worldseed.systems.state import StructureInstance, pos_key
from worldseed.ui.screens import equipment_screen, health_screen


class SurvivalTests(unittest.TestCase):
    def setUp(self):
        self.sim, self.db = prepared_engine(self)
        self.pid = self.sim.player_id
        self.inv = self.sim.entities.get(self.pid, Inventory)
        self.v = self.sim.entities.get(self.pid, Vitals)
        self.source = self.sim.player_pos.moved(1, 0)
        p = self.source
        self.sim.visible_tiles_set.add(pos_key(p.x, p.y, p.z))

    def fire(self):
        p = self.sim.player_pos.moved(-1, 0)
        self.sim.state.structures[pos_key(p.x,p.y,p.z)] = StructureInstance('core:campfire',p.x,p.y,p.z)

    def set_ambient(self, degrees):
        sim = self.sim
        base = -25 + sim.world.generator.sample_fields(sim.player_pos).temperature * 65 // 65535
        weather = sim.environment.weather.at
        patcher = patch.object(sim.environment.weather, 'at',
                               side_effect=lambda *args: dict(weather(*args), temp_delta=degrees-base))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_salty_and_inaccessible_sources_cannot_spend_time_or_change_stock(self):
        sim = self.sim
        self.fire()
        self.inv.add('core:clay_pot', 1)
        self.inv.add('core:raw_game_meat', 2)
        self.v.thirst = 80
        sim.environment.add_water(self.source, 100)
        before = (sim.clock.minute, sim.turn, dict(self.inv.items), self.v.thirst)
        for tid in ('core:ocean_shallow', 'core:estuary_deep', 'core:water'):
            sim.world.set_terrain(self.source, tid)
            self.assertEqual(sim.water_access().source, 'salty', tid)
            sim.execute(DrinkCommand(self.pid))
            sim.execute(CollectWaterCommand(self.pid))
            sim.execute(CookMealCommand(self.pid, 'core:stew', ('core:raw_game_meat',)*2))
            self.assertEqual((sim.clock.minute, sim.turn, self.inv.items, self.v.thirst), before)
        sim.world.set_terrain(self.source, 'core:river')
        sim.visible_tiles_set.clear()
        self.assertFalse(sim.water_access(self.source).can_drink)
        self.assertFalse(sim.water_access(self.source.moved(1, 0)).can_collect)

    def test_untreated_river_and_boiled_water_require_distinct_costs(self):
        sim = self.sim
        sim.world.set_terrain(self.source, 'core:river')
        access = sim.water_access(self.source)
        self.assertIn('illness', access.drink_note)
        self.assertIn('pot', access.collection_note)
        self.assertIn('fire', access.collection_note)
        self.v.thirst = 80
        self.assertGreater(sim._drink(DrinkCommand(self.pid, self.source)), 0)
        self.assertEqual(self.v.thirst, 35)
        self.inv.add('core:clay_pot', 1)
        self.assertFalse(sim.water_access().can_collect)
        self.fire()
        self.assertTrue(sim.water_access().can_collect)
        self.assertGreater(sim._collect_water(CollectWaterCommand(self.pid, self.source)), 0)
        self.assertEqual(self.inv.count('core:clean_water'), 1)
        # A targeted click never redirects to another source, even carried water.
        self.assertFalse(sim.water_access(sim.player_pos).can_drink)
        self.assertIn('1 carried', sim.water_access().drink_note)
        hydration = sim.registry.items['core:clean_water'].hydration
        self.assertIn(f'+{hydration} water', sim.water_access().drink_note)
        self.assertGreater(sim._drink(DrinkCommand(self.pid)), 0)
        self.assertEqual(self.inv.count('core:clean_water'), 0)
        self.assertEqual(self.v.thirst, 35-hydration)

    def test_well_beats_carried_water_but_destroyed_well_is_not_accessible(self):
        sim = self.sim
        self.v.thirst = 65
        self.inv.add('core:clean_water', 1)
        self.inv.add('core:wooden_bowl', 1)
        well = SimpleNamespace(tags={'well'})
        structure = SimpleNamespace(destroyed=False)
        overlay = sim.settlement_physicalization
        with patch.object(overlay, 'piece_def_at', side_effect=lambda p: well if p==self.source else None), \
             patch.object(overlay, 'structure_at', return_value=structure):
            self.assertIn('+55 water', sim.water_access().drink_note)
            self.assertGreater(sim._drink(DrinkCommand(self.pid)), 0)
            self.assertEqual(self.v.thirst, 10)
            self.assertEqual(self.inv.count('core:clean_water'), 1)
            self.assertGreater(sim._collect_water(CollectWaterCommand(self.pid, self.source)), 0)
            self.assertEqual(self.inv.count('core:clean_water'), 2)
            structure.destroyed = True
            self.assertFalse(sim.water_access(self.source).can_drink)
            self.assertEqual(sim._collect_water(CollectWaterCommand(self.pid, self.source)), 0)
            self.assertEqual(self.inv.count('core:clean_water'), 2)

    def test_cooking_spends_carried_water_only_once_after_a_valid_recipe(self):
        sim = self.sim
        self.inv.add('core:clean_water', 2)
        self.inv.add('core:clay_pot', 1)
        self.inv.add('core:raw_game_meat', 4)
        cmd = CookMealCommand(self.pid, 'core:stew', ('core:raw_game_meat',)*2)
        self.assertIn('1 carried', sim.water_access().cooking_note)
        self.assertEqual(sim._cook(cmd), 0)
        self.assertEqual(self.inv.count('core:clean_water'), 2)
        self.fire()
        self.assertGreater(sim._cook(cmd), 0, sim.log[-1].message)
        self.assertEqual(self.inv.count('core:clean_water'), 1)
        sim.world.set_terrain(self.source, 'core:river')
        self.assertIn('nearby', sim.water_access().cooking_note)
        self.assertGreater(sim._cook(cmd), 0)
        self.assertEqual(self.inv.count('core:clean_water'), 1)
        self.assertEqual(len(sim.state.prepared_meals), 2)

    def test_sheltered_night_and_cabin_floor_storage_survive_reload(self):
        sim = self.sim
        site = finish_cabin(self, sim)
        outside = sim.player_pos
        self.set_ambient(-5)
        self.assertLess(thermal_conditions(sim).drift, 0)
        sim.environment.add_water(outside, 100)
        self.assertTrue(sim.water_access().nearby)
        self.assertIn('You enter', sim.interiors.enter(door_uid(site)))
        self.assertFalse(sim.water_access().nearby)
        self.assertEqual(thermal_conditions(sim).drift, 0)
        self.v.hp, self.v.blood, self.v.stamina, self.v.pain = 70, 80, 10, 14
        sim.execute(DropCommand(self.pid, 'core:wood', 2))
        self.assertEqual(self.inv.count('core:wood'), 1)
        start = sim.clock.minute
        sim.execute(RestCommand(self.pid, 480))
        self.assertEqual(sim.clock.minute - start, 480)
        self.assertEqual((self.v.body_temp, self.v.hp, self.v.blood), (50, 78, 88))
        self.assertLess(self.v.pain, 14)
        self.assertGreater(self.v.stamina, 10)
        resumed, _ = reload_engine(self, sim, self.db)
        resumed.execute(PickupCommand(self.pid))
        self.assertEqual(resumed.entities.get(self.pid, Inventory).count('core:wood'), 3)
        self.assertFalse(resumed.interiors.current_plan().piles)
        self.assertIn('outside', resumed.interiors.exit())
        self.assertEqual(resumed.player_pos, outside)

    def test_exposed_night_cools_without_healing(self):
        self.set_ambient(-5)
        self.v.hp, self.v.blood = 70, 80
        with patch.object(self.sim, '_post_action'):
            self.sim.execute(RestCommand(self.pid, 480))
        self.assertLess(self.v.body_temp, 50)
        self.assertEqual((self.v.hp, self.v.blood), (70, 80))
        self.assertIn('find shelter', rest_conditions(self.sim).blockers)

    def test_treatment_reserves_and_meal_bonus_in_read_only_health_and_action_menus(self):
        sim = self.sim
        site = finish_cabin(self, sim)
        self.assertIn('You enter', sim.interiors.enter(door_uid(site)))
        self.set_ambient(10)
        wound = dict(bleeding=2, fracture=True, part='arm', severity=5)
        sim.state.player_wounds.append(wound)
        self.v.hunger = self.v.thirst = 75
        self.assertIn('bandage bleeding', rest_conditions(sim).blockers)
        before = deepcopy(sim.state.to_dict())
        ctx = SimpleNamespace(sim=sim, player_id=self.pid)
        with patch('worldseed.app._select', return_value=None) as select:
            _rest_menu(ctx, None)
            self.assertIn('Recovery blocked', select.call_args.kwargs['subtitle'])
            self.assertIn('Estimated reserves on waking', select.call_args.kwargs['subtitle'])
            rows = dict(select.call_args.args[2])
            self.assertIn('No healing', rows['60'])
            self.assertIn('Food 9 · Water 5 · HP at risk', rows['480'])
        with patch('worldseed.app._stack_menu', side_effect=['survival', None]) as menu:
            _action_palette(ctx, None)
            self.assertIn('freshwater', dict(menu.call_args.args[2])['drink'])
        for text in (health_screen(sim, 54), equipment_screen(sim, sim.registry, self.inv, 54)):
            self.assertIn('Bandage bleeding', text)
            self.assertIn('splint fractures', text)
            self.assertLessEqual(max(map(len, text.splitlines())), 54)
        self.assertEqual(sim.state.to_dict(), before)
        for item in ('core:bandage', 'core:splint'):
            self.inv.add(item, 1)
            sim.combat.treat_player_wound(0, item, self.inv)
            self.assertEqual(self.inv.count(item), 0)
        self.assertEqual(rest_conditions(sim).blockers, ('eat', 'drink'))
        self.v.hunger = self.v.thirst = 0
        sim.state.player_food_effects['well_fed'] = sim.clock.minute + 180
        self.assertIn('Well fed +1 HP/h for 3h', rest_conditions(sim).summary)
        self.v.hp = 80
        sim.execute(RestCommand(self.pid, 240))
        self.assertEqual(self.v.hp, 87)  # Four hours of rest, three hours well fed.

    def test_fully_offset_heat_and_cold_return_toward_neutral_without_overshoot(self):
        for ambient in (4, 33):
            with self.subTest(ambient=ambient):
                self.set_ambient(ambient)
                conditions = thermal_conditions(self.sim)
                self.assertEqual(conditions.drift, 0)
                for temp in (48, 50, 53):
                    self.assertEqual(conditions.after_hours(temp, 8), 50)
