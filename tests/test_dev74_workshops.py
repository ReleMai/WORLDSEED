"""Named workshop cash, demand, additional shifts and recovery."""
from copy import deepcopy
import unittest

from tests import test_dev72_livelihoods as village
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.state import LivingWorldState
from worldseed.systems.workshop_accounts import open_day, quote_order, workshop_summary


class WorkshopAccountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        village.VillageLivelihoodTests.setUpClass()

    def oven(self):
        f = village.VillageLivelihoodTests().fixture()
        f.town.stocks = {"core:wheat": 9, "core:wood": 9}
        f.proc = f.commerce.registry.settlement_processes["core:oven_grain"]
        f.good = f.proc.priority_good
        f.town.prices = {"core:wheat": 5, "core:wood": 6, f.good: 30}
        f.economy.ensure_work_assignments(f.town, 600)
        self.assertEqual(f.npc.assigned_process_id, f.proc.id)
        return f

    def test_paid_extra_period_reconciles_both_accounts_and_cannot_mint_goods(self):
        f = self.oven()
        cash = f.npc.wealth + f.town.wealth
        for minute in range(600, 990):
            f.ai.tick_update(minute, WorldPos(0, 0))
            if f.town.stocks.get(f.good) == 2:
                break
        book = workshop_summary(f.npc, minute)
        self.assertEqual(book["batches"], 2)
        self.assertEqual(book["fees"], 1)
        self.assertEqual(book["sales"], f.h.total_income)
        snacks = [r for r in f.state.market_transactions.values() if r.kind == "npc_purchase"]
        meal_cost = sum(r.copper_value for r in snacks)
        self.assertEqual(book["purchases"] + 1 + meal_cost, f.h.total_spent)
        self.assertEqual(book["cash_profit"] - meal_cost, f.npc.wealth - 200)
        self.assertEqual(book["operating_margin"], book["cash_profit"] - book["labor"])
        self.assertEqual(f.npc.wealth + f.town.wealth, cash)
        eaten = sum(r.requested.get("core:wheat", 0) for r in snacks)
        self.assertEqual(f.town.stocks, {"core:wheat": 7 - eaten, "core:wood": 7, f.good: 2})
        self.assertFalse(f.professions.plan_work(f.npc, f.town, minute))
        self.assertEqual(workshop_summary(f.npc, minute)["reason"], "shift full")
        self.assertEqual(len(f.state.activity_reservations), 2)

    def test_price_or_stock_shock_on_approach_aborts_before_debit(self):
        for reason in ("market supplied", "low margin", "buyer lacks cash"):
            f = self.oven()
            f.npc.tasks = f.professions.plan_work(f.npc, f.town, 600)
            if reason == "market supplied":
                f.town.stocks[f.good] = f.economy.targets[f.good]
            elif reason == "low margin":
                f.town.prices[f.good] = 2
            else:
                f.town.wealth = 0
            before = f.town.wealth, dict(f.town.stocks), f.npc.wealth
            f.npc.tasks.pop(0)
            f.ai.execute_tick(f.npc, f.town, 605, WorldPos(0, 0))
            self.assertEqual((f.town.wealth, f.town.stocks, f.npc.wealth), before)
            self.assertFalse(f.state.market_transactions)
            self.assertFalse(f.npc.tasks)
            self.assertEqual(workshop_summary(f.npc, 605)["reason"], reason)
            self.assertEqual(next(iter(f.state.activity_reservations.values())).status, "cancelled")

    def test_unrelated_carried_items_and_unsold_batches_are_not_receipts(self):
        f = self.oven()
        for minute in range(600, 810):
            f.ai.tick_update(minute, WorldPos(0, 0))
            if f.npc.inventory.get(f.good):
                break
        self.assertEqual(workshop_summary(f.npc, minute)["sales"], 0)
        self.assertGreater(workshop_summary(f.npc, minute)["materials"], 0)
        f.npc.x = f.npc.y = 0
        f.npc.inventory[f.good] += 2
        task = dict(action="commerce_sell", items={f.good: 3}, workshop_site=f.npc.workplace_id)
        self.assertTrue(f.commerce.execute(f.npc, f.town, task, minute + 1))
        self.assertFalse(f.commerce.execute(f.npc, f.town, task, minute + 2))
        self.assertEqual(workshop_summary(f.npc, minute + 2)["sales"] * 3, f.h.total_income)

    def test_growth_contraction_closure_and_paid_reopening(self):
        f = self.oven()
        for day in (0, 1):
            open_day(f.npc, day).update(sales=25, purchases=11, materials=11, labor=1, batches=1)
        self.assertEqual(workshop_summary(f.npc, 2880)["limit"], 4)
        open_day(f.npc, 2).update(materials=11, labor=1, batches=1)
        self.assertEqual(workshop_summary(f.npc, 4320)["limit"], 1)
        for day in (3, 4, 5):
            open_day(f.npc, day, "no order")
        now = 5 * 1440
        self.assertEqual(workshop_summary(f.npc, now)["status"], "closed")
        f.town.prices[f.good] = 15
        self.assertEqual(quote_order(f.commerce, f.npc, f.town, f.proc, f.proc.inputs, now, 35)[0], 0)
        f.town.prices[f.good] = 30
        f.economy.ensure_work_assignments(f.town, now + 600)
        for minute in range(now + 600, now + 900):
            f.ai.tick_update(minute, WorldPos(0, 0))
            if f.town.stocks.get(f.good):
                break
        self.assertEqual(f.town.stocks.get(f.good), 1)
        book = workshop_summary(f.npc, minute)
        self.assertEqual((book["status"], book["today"], book["limit"]), ("reopening", 1, 1))

    def test_mixed_failed_bids_and_missing_food_are_explained(self):
        f = self.oven()
        f.town.stocks = {"core:wheat": 14, "core:wood": 59, "core:turnip": 22, "core:cabbage": 2}
        f.town.prices.update({f.good: 1, "core:hearth_root_stew": 1, "core:bean_crispbread": 50})
        f.economy.ensure_work_assignments(f.town, 1440)
        self.assertFalse(f.npc.assigned_process_id)
        self.assertEqual(workshop_summary(f.npc, 1440)["reason"], "low margin or missing inputs")
        self.assertFalse(f.state.market_transactions)

    def test_drinking_water_is_not_an_oven_expense(self):
        f = self.oven()
        f.town.stocks["core:clean_water"] = 2
        tasks = f.professions._withdraw_tasks(f.npc, f.town, None, {"core:clean_water": 1},
                                             600, "core:draw_settlement_water")
        self.assertTrue(f.commerce.execute(f.npc, f.town, tasks[-1], 601))
        self.assertGreater(f.h.total_spent, 0)
        self.assertEqual(workshop_summary(f.npc, 601)["purchases"], 0)

    def test_bounded_reload_read_only_and_corruption_rejected(self):
        f = self.oven()
        for day in range(31):
            f.professions.review_workshop(f.npc, f.town, day)
            f.professions.review_workshop(f.npc, f.town, day)
        raw = f.state.to_dict()
        actor = raw["npcs"][f.npc.uid]
        self.assertEqual([r["day"] for r in actor["workshop_days"]], list(range(24, 31)))
        restored = LivingWorldState.from_dict(deepcopy(raw)).npcs[f.npc.uid]
        self.assertEqual(restored.workshop_days, f.npc.workshop_days)
        self.assertIsNone(workshop_summary(f.npc, 45 * 1440))
        self.assertEqual(f.state.to_dict(), raw)
        actor["workshop_days"][-1]["fees"] = -2
        self.assertIn(f"invalid workshop accounts: {f.npc.uid}", validate_sim_state(raw))
        del actor["workshop_days"]
        self.assertEqual(LivingWorldState.from_dict(raw).npcs[f.npc.uid].workshop_days, [])
