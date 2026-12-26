"""Real purses, finite food quotes and emergency sales across save boundaries."""
import unittest
from copy import deepcopy
from types import SimpleNamespace

from tests import test_npc_production_economy as fixtures
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import household_budget, household_meals
from worldseed.systems.civics import CivicsSystem
from worldseed.systems.household_economy import HouseholdEconomySystem, record_work_trade
from worldseed.systems.state import LivingWorldState


class HouseholdBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.NPCProductionEconomyTests.setUpClass()
        cls.registry = fixtures.NPCProductionEconomyTests.registry

    def setUp(self):
        self.f = f = fixtures.NPCProductionEconomyTests().fixture()
        f.npc.family_uid = "family"
        f.access.interiors = SimpleNamespace(sim=None)
        self.system = system = HouseholdEconomySystem(f.state, b"house", self.registry, f.economy)
        system.storage_access = f.access
        system.commerce = f.commerce
        system.active_carrier = lambda npc: True
        f.ai.attach_households(system)
        self.h = system.sync()[0]
        f.town.stocks = {"core:wheat": 20, "core:beans": 20}
        f.town.prices = {"core:wheat": 4, "core:beans": 6}

    def test_market_and_cash_shortages_are_distinct(self):
        f = self.f
        f.town.stocks = {"core:wheat": 1, "core:beans": 1}
        f.npc.wealth = 5
        self.system.daily_update(1440)
        budget = household_budget.latest_budget(self.h)
        self.assertEqual((budget["meal_cost"], budget["market_gap"], budget["cash_gap"]), (10, 0, 5))
        self.assertEqual((budget["status"], budget["food_gap"]), ("cash short", 1))
        order, = f.state.household_deliveries.values()
        self.assertEqual((order.item_id, order.quantity), ("core:wheat", 1))
        self.assertTrue(self.system.pickup_delivery(order.uid, f.npc.uid, 1450))
        f.town.stocks.clear()
        self.system.daily_update(2880)
        # One meal is in the pack and has a delivery record. Count it once.
        budget = household_budget.latest_budget(self.h)
        self.assertEqual((budget["status"], budget["covered"], budget["market_gap"]), ("market short", 1, 1))
        self.assertEqual((budget["expenses"], budget["income"], budget["savings_change"]), (4, 0, -4))

    def test_secure_family_diversifies_without_spending_tomorrows_money(self):
        f = self.f
        self.system._ledger(self.h, 1200, "meal", item="core:wheat", member=f.npc.uid, source="pack")
        self.system.daily_update(1440)
        order, = f.state.household_deliveries.values()
        self.assertEqual(order.item_id, "core:beans")
        self.assertGreaterEqual(f.npc.wealth, 8)
        self.assertEqual(f.town.stocks["core:beans"] + order.quantity, 20)
        self.assertEqual(f.npc.wealth + f.town.wealth, 10200)

    def test_addresses_share_purses_but_not_pantry_or_first_helpings(self):
        f = self.f
        other = deepcopy(f.npc)
        other.uid, other.home_id, other.wealth = "other", "second", 0
        f.state.npcs[other.uid] = other
        c = deepcopy(f.home)
        c.uid, c.property_id, c.owner = "other-home", other.home_id, other.uid
        f.state.containers["second"] = c
        f.npc.wealth = 8
        self.system.daily_update(1440)
        self.assertEqual({d.destination_uid: d.quantity for d in f.state.household_deliveries.values()},
                         {f.home.uid: 1, c.uid: 1})
        self.assertEqual(household_budget.latest_budget(self.h)["food_gap"], 2)
        f.home.items["core:wheat"] = 8
        self.system.daily_update(2880)
        self.assertEqual(household_budget.latest_budget(self.h)["covered"], 3)

    def test_wages_sales_and_fees_survive_history_compaction_once(self):
        f = self.f
        f.town.stocks.clear()
        self.system.daily_update(1440)
        f.npc.work_assignment_day, f.npc.work_hours_today = 1, 8
        for _ in range(85):
            f.npc.wealth += 1
            f.town.wealth -= 1
            record_work_trade(f.state, f.npc, 1500, "sale", 1, {"core:stone": 1})
        f.npc.wealth -= 4
        f.town.wealth += 4
        record_work_trade(f.state, f.npc, 1600, "fixture_fee", 4, {})
        self.system.daily_update(2880)
        self.system.daily_update(2880)
        row = household_budget.latest_budget(self.h)
        self.assertEqual((row["income"], row["expenses"], row["workers"]), (91, 4, 1))
        self.assertEqual(row["savings_change"], 87)
        self.assertEqual(len(self.h.budgets), 2)
        self.assertEqual(f.npc.wealth + f.town.wealth, 10200)
        for day in range(3, 12):
            self.system.daily_update(day * 1440)
        self.assertEqual(len(self.h.budgets), 7)
        self.assertTrue(all(r["income"] == 0 for r in self.h.budgets))
        raw = f.state.to_dict()
        restored = LivingWorldState.from_dict(raw).households[self.h.uid]
        self.assertEqual(restored.budgets, self.h.budgets)
        self.assertTrue(household_budget.valid_budgets(restored.budgets))
        raw["households"][self.h.uid]["budgets"][-1]["cash"] = -1
        self.assertIn("invalid household budgets: family", validate_sim_state(raw))
        del raw["households"][self.h.uid]["budgets"]
        self.assertEqual(LivingWorldState.from_dict(raw).households[self.h.uid].budgets, [])

    def test_civic_payments_reconcile_with_purses(self):
        f = self.f
        f.npc.occupation = "guard"
        f.town.law["tax"] = 15
        civic = CivicsSystem(f.state, b"house", SimpleNamespace(record=lambda *a, **k: None))
        opening = f.npc.wealth
        civic.monthly_update(30 * 1440)
        self.assertEqual(f.npc.wealth - opening, self.h.total_income - self.h.total_spent)
        self.assertEqual(self.h.total_income, 3)
        self.assertGreaterEqual(self.h.total_spent, 3)

    def test_distress_sale_requires_real_surplus_arrival_and_payment(self):
        f = self.f
        f.npc.wealth = 0
        f.home.items = {"core:stone": 3, "core:wood": 5, "core:wheat_seed": 6}
        f.town.prices["core:stone"] = 8
        f.ai.generate_plan(f.npc, f.town, 660, "eat")
        pickup, sale = f.npc.tasks[1], f.npc.tasks[3]
        self.assertEqual(pickup["items"], {"core:stone": 1})
        self.assertFalse(f.commerce.execute(f.npc, f.town, pickup, 670))
        f.npc.tasks = f.npc.tasks[2:]
        f.npc.x, f.npc.y = -5, 4
        self.assertTrue(f.commerce.execute(f.npc, f.town, pickup, 680))
        self.assertEqual((f.npc.wealth, f.home.items["core:stone"]), (0, 2))
        f.npc.x, f.npc.y = 0, 0
        f.npc.tasks = f.npc.tasks[2:]
        self.assertTrue(f.commerce.execute(f.npc, f.town, sale, 700))
        self.assertEqual((f.npc.wealth, f.town.stocks["core:stone"]), (6, 1))
        self.assertTrue(household_meals.buy_meal(self.system, f.npc, f.town, 710))
        self.assertEqual((f.npc.wealth, self.h.total_income, self.h.total_spent), (2, 6, 4))
        self.assertFalse(household_meals.plan_distress_sale(self.system, f.npc, f.town, 730))
        self.assertEqual(f.town.wealth + f.npc.wealth, 10000)

    def test_last_possession_protected_after_another_actor_takes_one(self):
        f = self.f
        f.npc.wealth = 0
        f.home.items = {"core:stone": 2}
        self.assertTrue(household_meals.plan_distress_sale(self.system, f.npc, f.town, 660))
        pickup = f.npc.tasks[1]
        f.npc.tasks = f.npc.tasks[2:]
        f.home.items["core:stone"] = 1
        f.npc.x, f.npc.y = -5, 4
        self.assertTrue(f.commerce.execute(f.npc, f.town, pickup, 680))
        self.assertEqual(f.home.items["core:stone"], 1)
        self.assertFalse(f.npc.tasks)
        self.assertEqual(f.npc.inventory, {})
