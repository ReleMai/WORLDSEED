"""Production, career and household checks against the same live game APIs."""
from copy import copy
from dataclasses import replace
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.economy import EconomySystem
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.industry import (career_line, household_lines, household_trade, industry_lines,
                                        input_requirements)
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState
from worldseed.systems.workshop_accounts import workshop_summary


STEEL = ("core:iron_mining", "core:coal_mining", "core:hunting", "core:iron_smelt",
         "core:workshop_steel_billet", "core:workshop_steel_helmet")


class _Game(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def game(self, ids=STEEL):
        registry = copy(self.registry)
        if ids:
            registry.settlement_processes = {key: self.registry.settlement_processes[key] for key in ids}
        state = LivingWorldState()
        town = SettlementState("town:1", "Hill", 0, 0, 0, 0, 320, "", "", "",
                               knowledge=["tech:smelting", "tech:steelmaking"])
        state.settlements[town.uid] = town
        for uid, occupation, age in (("npc:1", "smith", 44), ("npc:2", "child", 16)):
            state.npcs[uid] = NPCState(uid, uid, age, occupation, [], 0, 0, 0, town.uid, "",
                                        family_uid="family:1", wealth=0)
        teacher, student = state.npcs.values()
        student.parents.append(teacher.uid)
        teacher.skills["smithing"] = 9
        teacher.children.append(student.uid)
        economy = EconomySystem(state, registry, b"steel", Mock())
        households = HouseholdEconomySystem(state, b"steel", registry, economy)
        family, = households.sync()
        return SimpleNamespace(state=state, town=town, registry=registry, family=family, households=households,
                               teacher=teacher, student=student, economy=economy)

    def shift(self, game):
        reservations = game.economy._reserve_labor(game.town, 0)
        self.assertEqual(game.student.occupation, "smith")
        for role, cap in game.town.labor_pool.items():
            self.assertLessEqual(sum(n for p, n in reservations if p.occupation == role), cap)
        game.student.skills["smithing"] = 2
        game.student.skill_xp["smithing"] = 120
        for actor in (game.student, game.teacher):
            actor.work_assignment_day = 0
            actor.work_hours_today = 8
        game.households.daily_update(1440)


class IndustryTests(_Game):
    def test_ore_to_steel_to_helmet_shares_coal_and_uses_stock_once(self):
        g = self.game()
        # Five hands can plan only two full two-worker smelting batches.
        self.assertEqual(input_requirements(g.economy, g.town)["core:iron_ore"], 4)
        g.town.population = 560
        demand = input_requirements(g.economy, g.town)
        self.assertEqual(demand, {"core:steel_billet": 4, "core:iron_bloom": 4, "core:iron_ore": 8,
                                  "core:coal": 12, "core:hide": 4})
        g.town.stocks = {"core:steel_billet": 2, "core:iron_bloom": 1}
        demand = input_requirements(g.economy, g.town)
        self.assertEqual((demand["core:coal"], demand["core:iron_ore"]), (5, 2))
        self.assertEqual(demand, input_requirements(self.game(reversed(STEEL)).economy, g.town))
        g.town.stocks.update({"core:iron_ore": 2, "core:coal": 5, "core:hide": 4})
        for key, batches in zip(STEEL[-3:], (1, 2, 4), strict=True):
            proc = g.registry.settlement_processes[key]
            self.assertEqual(g.economy._run_process(g.town, proc, 20), batches)
            self.assertEqual(g.economy._run_process(g.town, proc, 20), 0)
        self.assertEqual({k: v for k, v in g.town.stocks.items() if v}, {"core:steel_helmet": 4})
        self.assertEqual(input_requirements(g.economy, g.town), {})

    def test_knowledge_and_crew_gates_do_not_create_orders_or_stock(self):
        g = self.game()
        g.town.knowledge.clear()
        self.assertEqual(input_requirements(g.economy, g.town), {})
        g.town.knowledge.append("tech:steelmaking")
        g.town.labor_pool["smith"] = 0
        self.assertEqual(input_requirements(g.economy, g.town), {})
        self.assertFalse(g.town.stocks)
        g.town.labor_pool["smith"] = 2
        self.assertIn("core:iron_bloom", input_requirements(g.economy, g.town))
        self.assertNotIn("core:iron_ore", input_requirements(g.economy, g.town))

    def test_cycle_is_left_to_the_existing_stock_scheduler(self):
        g = self.game()
        r = g.registry.settlement_processes
        # A mod adds an alternative recovery step consuming a downstream item.
        g.registry.settlement_processes = {
            "core:iron_smelt": replace(r["core:iron_smelt"], inputs={"core:steel_billet": 2}),
            **{k: r[k] for k in STEEL[-2:]},
        }
        self.assertEqual(input_requirements(g.economy, g.town), {"core:steel_billet": 4, "core:hide": 4})

    def test_apprentice_mentoring_finite_wages_and_no_repeat_on_reload(self):
        g = self.game()
        g.town.wealth = 21
        self.shift(g)
        self.assertEqual((g.teacher.wealth, g.student.wealth, g.town.wealth), (14, 7, 0))
        self.assertEqual((g.student.skills["smithing"], g.student.skill_xp["smithing"]), (3, 6))
        self.assertEqual(g.family.total_income, 21)
        self.assertEqual(household_trade(g.state, g.family), "smith")
        restored = LivingWorldState.from_dict(g.state.to_dict())
        economy = EconomySystem(restored, g.registry, b"steel", Mock())
        system = HouseholdEconomySystem(restored, b"steel", g.registry, economy)
        system.daily_update(1440)
        system._pay_prior_work(restored.households["family:1"], 1450)
        self.assertEqual(restored.npcs["npc:2"].skill_xp["smithing"], 6)
        self.assertEqual(restored.households["family:1"].total_income, 21)
        self.assertEqual(sum(n.wealth for n in restored.npcs.values()), 21)

    def test_training_steps_change_actual_town_pay_without_changing_total_cash(self):
        for rank, expected in ((1, 10), (3, 11), (6, 12), (9, 14)):
            g = self.game()
            g.teacher.skills["smithing"] = rank
            g.teacher.work_assignment_day = 0
            g.teacher.work_hours_today = 8
            before = g.town.wealth
            g.households.daily_update(1440)
            self.assertEqual((g.teacher.wealth, g.town.wealth), (expected, before - expected))

    def test_family_capital_respects_food_floor_and_specialty(self):
        g = self.game()
        commerce = NPCCommerceSystem(g.state, g.registry, g.economy, None, None, None)
        g.teacher.wealth = 100
        g.student.occupation = "smith"
        self.assertEqual(commerce.input_budget(g.student, g.town), 0)
        g.town.stocks["core:bread"] = 80
        meal = g.economy.trade_price(g.town.uid, "core:bread", True)
        self.assertEqual(commerce.input_budget(g.student, g.town), (100 - meal * 4) // 2)
        g.student.occupation = "miner"
        self.assertEqual(commerce.input_budget(g.student, g.town), 0)

    def test_no_shift_no_training_and_children_do_not_claim_labor(self):
        g = self.game()
        g.student.age = 15
        g.economy._reserve_labor(g.town, 0)
        g.households.daily_update(1440)
        self.assertEqual(g.student.occupation, "child")
        self.assertEqual(g.student.assigned_process_id, "")
        self.assertFalse(g.teacher.skill_xp)
        self.assertFalse(g.family.total_income)

    def test_readouts_are_observational(self):
        g = self.game()
        before = g.state.to_dict()
        with industry_batches(g, Mock()) as stats:
            self.assertIn("Master smith", career_line(g.teacher))
            self.assertIn("smith", household_lines(g.state, g.family)[0])
            self.assertTrue(any("Coal" in line for line in industry_lines(g.economy, g.town)))
        self.assertEqual((stats["batches"], stats["errors"]), (0, 0))
        self.assertEqual(g.state.to_dict(), before)

    def test_bad_reply_rejected_before_reservations_and_training(self):
        baseline, g = self.game(), self.game()
        self.shift(baseline)
        client = Mock()
        client.simulation.return_value = ([-1], 1)
        with industry_batches(g, client) as stats:
            self.shift(g)
        self.assertEqual(g.state.to_dict(), baseline.state.to_dict())
        self.assertEqual((stats["errors"], stats["fallback"], client.simulation.call_count), (1, 3, 1))


class WorkshopCareerTests(unittest.TestCase):
    def test_master_cook_can_reserve_and_pay_for_an_extra_real_batch(self):
        from tests.test_dev74_workshops import WorkshopAccountsTests
        WorkshopAccountsTests.setUpClass()
        times = []
        for rank, batches in ((1, 2), (9, 3)):
            game = WorkshopAccountsTests().oven()
            game.npc.skills["cooking"] = rank
            times.append(game.professions._minutes(game.npc, game.proc))
            balance = game.town.wealth + game.npc.wealth
            wood = game.town.stocks["core:wood"]
            for minute in range(600, 990):
                game.ai.tick_update(minute, WorldPos(0, 0))
            book = workshop_summary(game.npc, minute)
            self.assertEqual((book["batches"], book["fees"]), (batches, batches - 1))
            self.assertEqual(game.town.stocks[game.good], batches)
            self.assertEqual(wood - game.town.stocks["core:wood"], batches)
            self.assertEqual(game.town.wealth + game.npc.wealth, balance)
        self.assertLess(times[1], times[0])


@unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood terrain DLL unavailable")
class NativeIndustryTests(_Game):
    def test_active_reservations_careers_and_complete_household_state(self):
        baseline, g = self.game(), self.game()
        self.shift(baseline)
        with terrain_worker() as client, industry_batches(g, client, verify=True) as stats:
            self.shift(g)
        self.assertEqual(g.state.to_dict(), baseline.state.to_dict())
        self.assertEqual((stats["verified"], stats["batches"], stats["fallback"], stats["errors"]), (3, 3, 0, 0))

    def test_all_content_and_rank_boundaries(self):
        g = self.game(None)
        with terrain_worker() as client, industry_batches(g, client, verify=True) as stats:
            for day in range(10):
                g.town.population = 1 + day * 99
                g.town.stocks = {good: (i + day*3) % 13 for i, good in enumerate(g.registry.items)}
                input_requirements(g.economy, g.town)
            rows = []
            for i in range(1000):
                rank = i % 11
                rows.extend((i // 20, i % 20 // 5, rank, 69+28*rank, i % 13, 6 + i % 7))
            g.economy.industry.shifts(1000, rows)
        self.assertEqual((stats["batches"], stats["verified"], stats["fallback"], stats["errors"]), (11, 11, 0, 0))
