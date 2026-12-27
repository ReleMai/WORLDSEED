"""Local metabolism consumes real servings and whole work hours only once."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from tests import test_npc_production_economy as production
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import household_meals, metabolism, npc_metabolism, npc_water
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.household import budget_rows


class ResidentMetabolismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        production.NPCProductionEconomyTests.setUpClass()
        cls.registry = production.NPCProductionEconomyTests.registry

    def setUp(self):
        self.reset_household()

    def reset_household(self):
        f = self.f = production.NPCProductionEconomyTests().fixture()
        self.npc = f.npc
        self.npc.family_uid = "family:diet"
        f.access.interiors = SimpleNamespace(sim=None)
        self.system = HouseholdEconomySystem(f.state, b"diet", self.registry, f.economy)
        self.system.storage_access = f.access
        self.system.commerce = f.commerce
        self.system.active_carrier = lambda npc: True
        f.ai.attach_households(self.system)
        self.house, = self.system.sync()

    def test_active_hour_boundary_inside_outside_and_demoted(self):
        f, npc = self.f, self.npc
        f.state.interior_actors[npc.uid] = SimpleNamespace()
        self.assertEqual(npc.metabolism, {})
        for minute in (60, 60, 62):
            f.ai.decision_update(minute, WorldPos(0, 0))
        self.assertEqual((npc.hunger, npc.thirst, npc.rest), (3, 5, 2))
        self.assertEqual(npc.metabolism["active_hours"], 1)
        del f.state.interior_actors[npc.uid]
        f.ai.decision_update(120, WorldPos(0, 0))
        self.assertEqual(npc.metabolism["active_hours"], 2)
        self.assertEqual(npc.metabolism["kcal_spent"], 144)
        self.system.active_carrier = lambda actor: False
        before = dict(npc.metabolism)
        f.ai.decision_update(180, WorldPos(9000, 9000))
        self.assertEqual(npc.metabolism, before)
        self.system.active_carrier = lambda actor: True
        f.ai.decision_update(30 * 1440, WorldPos(0, 0))
        self.assertEqual(npc.metabolism["active_hours"], 3)

    def test_mixed_plate_requires_real_pickup_and_absorbs_each_unit_once(self):
        f, npc = self.f, self.npc
        f.home.items = {"core:wheat": 2, "core:turnip": 1, "core:beans": 1}
        supplies = dict(f.home.items)
        npc.hunger, npc.thirst = 70, 45
        steps = household_meals.pantry_steps(self.system, npc, f.town)
        self.assertFalse(household_meals.take_food(self.system, npc, f.town, steps[-1], 5))
        npc.x, npc.y = -5, 4
        self.assertTrue(household_meals.take_food(self.system, npc, f.town, steps[-1], 10))
        self.assertEqual(npc.inventory, supplies)
        self.assertFalse(f.home.items)
        self.assertFalse(npc.metabolism)
        self.assertTrue(household_meals.serve_carried(self.system, npc, 12))
        self.assertFalse(household_meals.serve_carried(self.system, npc, 13))
        self.assertFalse(npc.inventory)
        body = npc.metabolism
        meal = self.house.ledger[-1]
        self.assertEqual(meal["items"], supplies)
        for key in ("calories", "protein", "carbs", "fat", "fiber"):
            total = sum(getattr(self.registry.items[i], key) * n for i, n in supplies.items())
            self.assertEqual(meal[key], total)
            if key != "fiber":  # Fiber contributes to minerals and salts.
                self.assertEqual(body["digest_" + key], total)
        self.assertEqual(npc.thirst, 41)
        energy = body["energy"]
        npc_metabolism.advance_hour(npc, 60)
        self.assertGreater(body["digest_calories"], 0)
        npc_metabolism.advance_hour(npc, 120)
        self.assertEqual(body["stomach_ml"], 0)
        self.assertEqual(energy + body["kcal_eaten"], body["energy"] + body["kcal_spent"])
        self.assertTrue(npc_metabolism.valid(body))

    def test_market_uses_actual_asks_and_protects_cash_when_full(self):
        f, npc = self.f, self.npc
        f.town.stocks = {"core:bread": 2, "core:wheat": 10}
        f.town.prices = {"core:bread": 10, "core:wheat": 4}
        price = f.economy.trade_price(f.town.uid, "core:bread", True)
        self.assertEqual(npc_metabolism.daily_food_cost(self.system, f.town), 2 * price)
        cash = npc.wealth + f.town.wealth
        self.assertTrue(household_meals.buy_meal(self.system, npc, f.town, 500))
        self.assertEqual(f.town.stocks, {"core:bread": 1, "core:wheat": 10})
        self.assertEqual(self.house.total_spent, price)
        self.assertEqual(cash, npc.wealth + f.town.wealth)
        npc.metabolism["stomach_ml"] = metabolism.STOMACH_ML
        before = f.state.to_dict()
        self.assertFalse(household_meals.buy_meal(self.system, npc, f.town, 520))
        self.assertEqual(before, f.state.to_dict())

    def test_menu_addresses_actual_deficiency_and_respects_carried_water(self):
        f, npc = self.f, self.npc
        goods = {"core:beans": 6, "core:turnip": 6}
        body = npc_metabolism.body_for(npc)
        body["protein"] = 0
        self.assertIn("core:beans", npc_metabolism.select_meal(self.registry, npc, goods))
        body.update(protein=90, vitamins=0)
        self.assertIn("core:turnip", npc_metabolism.select_meal(self.registry, npc, goods))
        npc.thirst = 90
        npc_water.drink(f.professions, npc, f.town, {"water_use": "carried"})
        self.assertEqual(body["water_drunk"], 0)
        self.assertEqual(npc.thirst, 90)
        npc.inventory[npc_water.WATER] = 1
        npc_water.drink(f.professions, npc, f.town, {"water_use": "carried"})
        self.assertNotIn(npc_water.WATER, npc.inventory)
        self.assertEqual(body["water_drunk"], self.registry.items[npc_water.WATER].hydration)
        self.assertEqual(npc.thirst, 90 - body["water_drunk"])

    def test_active_forecast_counts_real_calories_and_paid_goods_once(self):
        f, npc = self.f, self.npc
        npc_metabolism.advance_hour(npc, 60)
        f.town.stocks = {"core:wheat": 25}
        f.town.prices = {"core:wheat": 4}
        f.home.items = {"core:wheat": 2}
        self.system.plan_procurement(self.house, 1440, workers=0)
        forecast = self.house.budgets[-1]
        self.assertEqual(forecast["meal_need"], 12)
        self.assertLess(forecast["covered"], 2)
        order, = f.state.household_deliveries.values()
        self.assertEqual(order.quantity + f.town.stocks["core:wheat"], 25)
        self.assertTrue(self.system.pickup_delivery(order.uid, npc.uid, 1450))
        self.assertFalse(household_meals.serve_carried(self.system, npc, 1460))
        self.assertEqual(npc.metabolism["kcal_eaten"], 0)
        available = list(self.system._provisions(self.house, 150))[0][-1]
        self.assertEqual(available["food"], (order.quantity + 2) * 144 // 150)

    def test_work_spends_energy_once_wages_cannot_overdraw(self):
        f, npc = self.f, self.npc
        idle = deepcopy(npc)
        npc.work_hours_today = 4
        for actor in (idle, npc):
            npc_metabolism.advance_hour(actor, 60)
            npc_metabolism.advance_hour(actor, 120)
        self.assertEqual(npc.metabolism["kcal_spent"] - idle.metabolism["kcal_spent"], 4 * 48)
        self.assertLess(npc.metabolism["stamina"], idle.metabolism["stamina"])
        self.assertGreater(npc.thirst, idle.thirst)
        f.town.stocks = {"core:wheat": 50}
        f.town.prices = {"core:wheat": 6}
        f.town.wealth = 29
        self.system._pay_prior_work(self.house, 1440)
        self.system._pay_prior_work(self.house, 1440)
        self.assertEqual((npc.wealth, f.town.wealth, self.house.total_income), (229, 0, 29))

    def test_shortages_reduce_actual_work_and_wound_recovery(self):
        f, npc = self.f, self.npc
        npc.occupation = "smith"
        proc = self.registry.settlement_processes["core:iron_smelt"]
        duration = f.professions._minutes(npc, proc)
        baseline = metabolism.healing_percent(f.state, npc)
        npc.thirst = 95
        for hour in range(1, 97):
            npc_metabolism.advance_hour(npc, hour * 60)
        self.assertEqual(npc.metabolism["thirsty_hours"], 96)
        self.assertGreater(npc.metabolism["deficient_hours"], 0)
        self.assertLess(npc.hp, 100)
        self.assertLess(npc.metabolism["fat_g"], 13000)
        self.assertGreater(f.professions._minutes(npc, proc), duration)
        self.assertLess(metabolism.healing_percent(f.state, npc), baseline)

    def test_legacy_reload_verifier_and_observation(self):
        f, npc = self.f, self.npc
        sim = SimpleNamespace(state=f.state, registry=self.registry, visible_tiles_set={"0,0,0"},
            settlement_physicalization=SimpleNamespace(shell_at=lambda p:None, cell_at=lambda p:None))
        legacy = f.state.to_dict()
        del legacy["npcs"][npc.uid]["metabolism"]
        self.assertEqual(LivingWorldState.from_dict(legacy).npcs[npc.uid].metabolism, {})
        npc_metabolism.advance_hour(npc, 60)
        self.assertEqual([], budget_rows(sim, npc))
        f.state.introduced_npcs = [npc.uid]
        f.state.discovered_npcs = [npc.uid]
        raw = json.loads(json.dumps(f.state.to_dict()))
        self.assertIn("Stored energy", dict(budget_rows(sim, npc)))
        self.assertEqual(raw, json.loads(json.dumps(f.state.to_dict())))
        restored = LivingWorldState.from_dict(raw).npcs[npc.uid]
        npc_metabolism.advance_hour(restored, 60)
        self.assertEqual(restored.metabolism, npc.metabolism)
        issue = f"invalid NPC metabolism: {npc.uid}"
        self.assertNotIn(issue, validate_sim_state(raw))
        for key, value in (("kcal_eaten", -1), ("protein", True), ("stamina", 101),
                           ("thirsty_hours", 100), ("digest_fat", 1)):
            row = dict(npc.metabolism)
            row[key] = value
            raw["npcs"][npc.uid]["metabolism"] = row
            self.assertIn(issue, validate_sim_state(raw))

    def fixed_shift_month(self, price):
        # Isolate the half-shift wage rule. Both households start at the stall
        # with identical finite stock, cash, hydration and completed hours.
        self.reset_household()
        f, npc, town = self.f, self.npc, self.f.town
        town.stocks = {"core:bread": 64}
        town.prices = {"core:bread": price}
        npc.inventory = {npc_water.WATER: 150}
        npc.wealth = 24
        cash = npc.wealth + town.wealth
        for day in range(30):
            npc.work_assignment_day, npc.work_hours_today = day, 0
            for hour in range(1, 25):
                minute = day * 1440 + hour * 60
                if 8 <= hour < 12:
                    npc.work_hours_today += 1
                if hour in (7, 18):
                    household_meals.buy_meal(self.system, npc, town, minute)
                if npc.thirst >= 40:
                    npc_water.drink(f.professions, npc, town, {"water_use": "carried"})
                npc_metabolism.advance_hour(npc, minute)
            self.assertEqual(self.system._pay_prior_work(self.house, minute), 1)
            self.assertEqual(npc.wealth + town.wealth, cash)
            self.assertEqual(24 + self.house.total_income - self.house.total_spent, npc.wealth)
            self.assertTrue(npc_metabolism.valid(npc.metabolism))
        count = 64 - town.stocks["core:bread"]
        body = npc.metabolism
        self.assertEqual(body["active_hours"], 720)
        self.assertEqual(body["kcal_eaten"], count * self.registry.items["core:bread"].calories)
        self.assertEqual(body["kcal_spent"], 30 * (24 * 72 + 4 * 48))
        self.assertEqual(body["thirsty_hours"], 0)
        self.assertLessEqual(len(self.house.ledger), 80)
        return count, body, self.house.total_income

    def test_month_of_paid_half_shifts_responds_to_price_squeeze(self):
        loaves, normal, wages = self.fixed_shift_month(10)
        fewer, squeezed, capped = self.fixed_shift_month(40)
        self.assertEqual(loaves, 60)
        self.assertLess(fewer, loaves)
        self.assertLess(wages, capped)
        self.assertEqual(capped, 30 * 48)
        self.assertGreater(normal["fat_g"], squeezed["fat_g"])
        self.assertGreater(normal["energy"], squeezed["energy"])

    def test_pantry_approach_cache_tracks_rearranged_rooms_and_obstructions(self):
        from worldseed.systems.interior_state import InteriorFurniture, InteriorPlan, InteriorRect
        from worldseed.systems.interiors import InteriorSystem
        system = InteriorSystem(SimpleNamespace(state=self.f.state))
        plan = InteriorPlan("house", "home", "door", 0, 0, 0, 6000, 5000, entry_x=500, entry_y=2500)
        cupboard = InteriorFurniture("pantry", "cabinet", 4100, 1800, 500, 500)
        plan.furniture.append(cupboard)
        first = system.fixture_target(plan, cupboard)
        self.assertIsNotNone(first)
        self.assertEqual(first, system.fixture_target(plan, cupboard))
        plan.walls.append(InteriorRect(3000, 0, 200, 5000))
        self.assertIsNone(system.fixture_target(plan, cupboard))
        plan.entry_x = 3700
        self.assertEqual(first, system.fixture_target(plan, cupboard))
        cupboard.y += 300
        self.assertNotEqual(first, system.fixture_target(plan, cupboard))
        blocker = InteriorFurniture("partition", "shelf", 3000, 0, 250, 5000)
        plan.entry_x = 500
        plan.walls.clear()
        plan.furniture.append(blocker)
        self.assertIsNone(system.fixture_target(plan, cupboard))
        blocker.solid = False
        self.assertIsNotNone(system.fixture_target(plan, cupboard))
        for i in range(260):
            cupboard.uid = f"pantry{i}"
            system.fixture_target(plan, cupboard)
        self.assertLessEqual(len(system._fixture_targets), 256)

    def test_local_staple_prices_follow_residents_and_preserve_stock(self):
        f, town = self.f, self.f.town
        goods = {"core:wheat": 60, "core:wood": 35}
        town.stocks = dict(goods)
        asks, wood = [], []
        for population in (1, 25, 50, 100, 125, 500):
            town.population = population
            town.prices.clear()
            before_refresh = f.economy.trade_price(town.uid, "core:wheat", True)
            f.economy.update_prices()
            asks.append(f.economy.trade_price(town.uid, "core:wheat", True))
            wood.append(f.economy.trade_price(town.uid, "core:wood", True))
            self.assertEqual(before_refresh, asks[-1])
            self.assertEqual(goods, town.stocks)
        self.assertEqual(asks[0], asks[1])
        self.assertLess(asks[1], asks[2])
        self.assertLess(asks[2], asks[3])
        self.assertLess(asks[3], asks[4])
        self.assertEqual(asks[4], asks[5])
        self.assertEqual(len(set(wood)), 1)

    def test_other_food_can_ease_scarcity_but_cannot_create_an_export_surplus(self):
        e, town = self.f.economy, self.f.town
        town.population = 100
        town.stocks = {"core:wheat": 5}
        scarce = e._local_price(town, "core:wheat")
        self.assertEqual(scarce, e._price("core:wheat", 5))
        town.stocks["core:wood"] = 900
        self.assertEqual(scarce, e._local_price(town, "core:wheat"))
        town.stocks["core:bread"] = 20
        moderate = e._local_price(town, "core:wheat")
        self.assertLess(moderate, scarce)
        e.update_prices()
        self.assertEqual(town.prices["core:wheat"], moderate)
        town.stocks["core:bread"] = 600
        base = e._price("core:wheat", e.targets["core:wheat"])
        self.assertLess(base, moderate)
        self.assertEqual(base, e._local_price(town, "core:wheat"))
        self.assertEqual(5, town.stocks["core:wheat"])
        town.stocks["core:wheat"] = 3 * e.targets["core:wheat"]
        self.assertLess(e._local_price(town, "core:wheat"), base)

    def test_appetite_tracks_actual_expenditure_and_undigested_food(self):
        npc = self.npc
        npc.hunger = 0
        body = npc_metabolism.body_for(npc)
        body["effort"] = 47
        npc_metabolism.advance_hour(npc, 60)
        self.assertEqual(npc.hunger, 119 // 24)
        body["effort"] = 1
        npc_metabolism.advance_hour(npc, 120)
        self.assertEqual(npc.hunger, (119 + 73) // 24)
        body["energy"] = 100
        fed = deepcopy(npc)
        fed.inventory = {"core:bread": 1}
        self.assertTrue(household_meals.serve_carried(self.system, fed, 130))
        npc_metabolism.advance_hour(fed, 180)
        npc_metabolism.advance_hour(npc, 180)
        self.assertLess(fed.hunger, 45)
        self.assertEqual(npc.hunger, 45)
        npc.inventory = {"core:cabbage": 1}
        self.assertTrue(household_meals.serve_carried(self.system, npc, 181))
        self.assertEqual(npc.hunger, 43)
