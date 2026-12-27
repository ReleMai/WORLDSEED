"""Exercise planning, a timed service at the market, payroll and reporting together."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests import test_npc_production_economy as fixtures
from tools.audit_village_life import cash_gini
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.household_budget import observe_budget
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.market_work import complete_shift, plan_shift
from worldseed.systems.state import LivingWorldState
from worldseed.systems.workshop_accounts import open_day
from worldseed.ui.household import budget_rows


class LocalMarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.NPCProductionEconomyTests.setUpClass()
        cls.registry = fixtures.NPCProductionEconomyTests.registry

    def setUp(self):
        self.f = f = fixtures.NPCProductionEconomyTests().fixture()
        n = f.npc
        n.wealth, n.family_uid, n.assigned_process_id, n.work_assignment_day = 0,"family","",0
        f.town.stocks["core:wheat"] = 4
        self.homes = h = HouseholdEconomySystem(f.state,b"market",self.registry,f.economy)
        f.ai.attach_households(h)
        h.commerce, h.storage_access = f.commerce, f.access
        f.access.interiors = SimpleNamespace(sim=None)
        h.active_carrier = lambda npc: True
        self.home = h.sync()[0]

    def test_only_fulfilled_work_can_draw_once_from_real_payroll(self):
        f, homes = self.f, self.homes
        n, town = f.npc, f.town
        f.economy.record_transaction(town.uid,"wage",town.uid,n.uid,copper_value=6,minute=1)
        f.economy.record_transaction(town.uid,"theft","thief",town.uid,copper_value=20,
                                     requested={"core:wood":3},minute=1)
        self.assertEqual(town.market_load,0)
        self.assertFalse(plan_shift(homes,n,town,600))
        f.economy.record_transaction(town.uid,"household_purchase","customer",town.uid,
                                     copper_value=16,minute=2,requested={"core:wheat":4})
        f.ai.generate_plan(n,town,600,"work")
        walk, work = n.tasks
        self.assertEqual(work["action"],"market_shift")
        self.assertFalse(f.ai._protected_plan(n))
        n.x, n.y = walk["x"]+5, walk["y"]
        work["started_minute"] = 600
        self.assertFalse(complete_shift(homes,n,town,work,660))
        n.x = walk["x"]
        self.assertFalse(complete_shift(homes,n,town,work,659))
        n.tasks = [work]
        self.assertTrue(f.ai._protected_plan(n))
        f.ai.execute_tick(n,town,660,f.commerce.market_position(town))
        self.assertEqual((n.work_hours_today,n.wealth,town.market_load),(1,0,2))
        self.assertFalse(complete_shift(homes,n,town,work,661))
        self.assertEqual(town.market_load,2)
        self.assertEqual(homes._pay_prior_work(self.home,1440),1)
        self.assertEqual(homes._pay_prior_work(self.home,1440),0)
        self.assertEqual(n.wealth,self.home.total_income)
        self.assertEqual(n.wealth+town.wealth,10000)
        self.assertEqual(town.stocks,{"core:wheat":4})

    def test_load_saturates_persists_and_defaults_to_zero(self):
        f=self.f
        f.economy.record_transaction(f.town.uid,"player_buy","customer",f.town.uid,copper_value=20,
                                     requested={"core:wood":300},minute=60)
        raw=f.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).settlements[f.town.uid].market_load,24)
        raw["settlements"][f.town.uid]["market_load"]=-1
        self.assertTrue(any("market load" in i for i in validate_sim_state(raw)))
        del raw["settlements"][f.town.uid]["market_load"]
        self.assertEqual(LivingWorldState.from_dict(raw).settlements[f.town.uid].market_load,0)
        self.assertEqual(cash_gini([0,10]),50)
        self.assertEqual(cash_gini([10,10]),0)
        self.assertIsNone(cash_gini([0,0]))

    def test_profile_needs_visibility_and_never_books_an_order(self):
        f=self.f
        observe_budget(self.home,1440,2,0,1,2,0,[(4,"core:wheat",1)])
        f.state.clock_minute=1440
        open_day(f.npc,1).update(purchases=4,materials=4,sales=9,labor=2,batches=1)
        sim=SimpleNamespace(state=f.state,registry=self.registry,visible_tiles_set={"0,0,0"},
            settlement_physicalization=SimpleNamespace(shell_at=lambda p:None,cell_at=lambda p:None))
        self.assertEqual(budget_rows(sim,f.npc),[])
        f.state.introduced_npcs=[f.npc.uid]
        f.state.discovered_npcs=[f.npc.uid]
        before=deepcopy(f.state.to_dict())
        rows=dict(budget_rows(sim,f.npc))
        self.assertIn("+5c",rows["Cash flow"])
        self.assertIn("+3c",rows["Operating margin"])
        self.assertIn("2c",rows["Can't afford"])
        self.assertEqual("1 portion unavailable",rows["Out of stock"])
        self.assertEqual(f.state.to_dict(),before)

    def test_promoting_an_expedition_splits_its_existing_funds_and_cargo(self):
        from worldseed.systems.generation import ProceduralSocietyGenerator
        from worldseed.systems.property_intrusion import PropertyStorageSystem
        from worldseed.systems.salvage_loot import provision_village
        gen = ProceduralSocietyGenerator(b"expedition", self.registry)
        state, town = self.f.state, self.f.town
        town.wealth, town.population = 120, 18
        cargo = dict(town.stocks)
        people = gen.promote_residents(state, town)
        self.assertEqual(len(people), 4)
        self.assertEqual(120, town.wealth + sum(n.wealth for n in people))
        self.assertGreaterEqual(town.wealth, 60)
        self.assertLess(town.wealth, 120)
        state = LivingWorldState.from_dict(state.to_dict())
        homes = [SimpleNamespace(uid="house", function="residence", destroyed=False)]
        self.assertEqual(0, PropertyStorageSystem._seed_household_food(
            SimpleNamespace(state=state, registry=self.registry), town, homes))
        self.assertEqual(0, provision_village(state, self.registry, b"expedition", town, homes))
        self.assertEqual(cargo, town.stocks)
        town.population = 0
        self.assertEqual([], gen.promote_residents(state, town))
