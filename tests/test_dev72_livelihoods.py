"""Regression coverage for paid kitchen work and reserve-driven allocation."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from tests import test_npc_production_economy as fixtures
from worldseed.core.coords import WorldPos
from worldseed.content.registry import ContentRegistry
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.workshops import supports_work_role


class VillageLivelihoodTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.NPCProductionEconomyTests.setUpClass()
        cls.registry=fixtures.NPCProductionEconomyTests.registry

    def fixture(self, piece="core:bakery_oven_piece"):
        f=fixtures.NPCProductionEconomyTests().fixture("cook","",piece)
        f.npc.work_assignment_day=-1
        f.npc.family_uid="family"
        f.town.population=26
        f.economy.attach_physical_labor_authority(f.professions)
        f.ai.attach_economy(f.economy)
        f.households=HouseholdEconomySystem(f.state,b"food",self.registry,f.economy)
        f.ai.attach_households(f.households)
        f.h=f.households.sync()[0]
        return f

    def test_barrel_is_not_a_kitchen_and_oven_remains_available_to_bakers(self):
        parts=self.registry.settlement_pieces
        self.assertFalse(supports_work_role(parts["core:water_barrel_piece"],"cook"))
        self.assertTrue(supports_work_role(parts["core:house_hearth_piece"],"cook"))
        for trade in ("cook","baker"):
            self.assertTrue(supports_work_role(parts["core:bakery_oven_piece"],trade))
        f=self.fixture("core:water_barrel_piece")
        f.town.stocks={"core:wheat":1,"core:wood":1}
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id,"")
        self.assertEqual(f.activities.plan_work(f.npc,f.town,600),[])

    def test_legacy_barrel_post_repaired_once_without_moving_worker_or_home(self):
        f=self.fixture("core:water_barrel_piece")
        skeleton=f.physical.skeleton_for(f.town.uid)
        skeleton.structures=[
            SimpleNamespace(uid=uid,function=role,destroyed=False)
            for uid,role in ((f.npc.home_id,"residence"),(f.npc.workplace_id,"residence"),
                             ("bakery","bakery"))]
        skeleton.rooms=[]
        skeleton.pieces.append(SimpleNamespace(uid="oven",piece_id="core:bakery_oven_piece",
                                              structure_plan_id="bakery",x=7,y=2))
        binder=SettlementPopulationBinder(f.state,self.registry,b"trade",f.physical)
        home=f.npc.home_id,f.npc.x,f.npc.y
        f.npc.tasks=[{"kind":"move","storage_task":True}]
        binder.bind_settlement(f.town,reposition_unbound=False)
        self.assertEqual(f.npc.workplace_id,"work:1")
        f.npc.tasks=[]
        for _ in range(2):
            binder.bind_settlement(f.town,reposition_unbound=False)
            self.assertEqual(f.npc.workplace_id,"bakery")
            self.assertEqual((f.npc.home_id,f.npc.x,f.npc.y),home)

    def test_named_orders_need_a_real_station_and_boolean_flag(self):
        for raw in ({"named_only":True},{"named_only":"true","station":"core:bakery_oven"}):
            registry=ContentRegistry()
            with patch.object(registry,"_json",return_value=[dict(raw,id="core:invalid")]):
                with self.assertRaisesRegex(ValueError,"named station"):
                    registry._load_settlement_processes(None)

    def test_cook_buys_inputs_then_stores_and_sells_one_exclusive_batch(self):
        f=self.fixture()
        f.town.stocks={"core:wheat":1,"core:wood":1}
        total=f.town.wealth+f.npc.wealth
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id,"core:oven_grain")
        proc=self.registry.settlement_processes[f.npc.assigned_process_id]
        self.assertEqual(f.economy._run_process(f.town,proc,4,0,600),0)
        self.assertEqual(f.town.stocks,{"core:wheat":1,"core:wood":1})
        for minute in range(600,840):
            f.ai.tick_update(minute,WorldPos(0,0))
            if f.town.stocks.get(proc.priority_good):break
        self.assertEqual(f.town.stocks.get(proc.priority_good),1)
        self.assertEqual(f.town.stocks["core:wheat"]+f.town.stocks["core:wood"],0)
        self.assertFalse(f.npc.inventory)
        self.assertEqual(total,f.town.wealth+f.npc.wealth)
        self.assertGreater(f.h.total_income,f.h.total_spent)
        self.assertEqual(f.npc.wealth-200,f.h.total_income-f.h.total_spent)
        self.assertEqual([t.direction for t in f.state.physical_goods_transfers.values()],
                         ["deposit","withdraw"])

    def test_negative_margin_or_insolvent_buyer_blocks_oven_assignment(self):
        for prices,cash in (({"core:wheat":40,"core:wood":40},200),({},0)):
            f=self.fixture()
            f.town.prices=prices
            f.town.wealth=cash
            f.town.stocks={"core:wheat":1,"core:wood":1}
            f.economy.ensure_work_assignments(f.town,600)
            self.assertEqual(f.npc.assigned_process_id,"")
            self.assertFalse(f.state.market_transactions)

    def test_solo_cook_and_healer_keep_a_meal_in_their_own_purse(self):
        f=self.fixture()
        f.town.stocks={"core:beans":1,"core:wood":1}
        f.town.prices={"core:beans":4,"core:wood":9}
        f.npc.wealth=12
        for occupation in ("cook","healer"):
            f.npc.occupation=occupation
            self.assertEqual(f.commerce.input_budget(f.npc,f.town),8)
            self.assertFalse(f.commerce.plan_inputs(f.npc,f.town,{"core:wood":1},600))
            self.assertEqual(f.npc.wealth,12)

    def test_shared_inputs_leave_one_meal_each_and_recheck_on_arrival(self):
        f=self.fixture()
        other=deepcopy(f.npc)
        other.uid="earner"
        other.wealth=18
        f.npc.wealth=0
        f.state.npcs[other.uid]=other
        f.households.sync()
        f.town.stocks={"core:beans":2,"core:wood":1}
        f.town.prices={"core:beans":4,"core:wood":9}
        order=f.commerce.plan_inputs(f.npc,f.town,{"core:wood":1},600)[-1]
        self.assertEqual(f.commerce.input_budget(f.npc,f.town),10)
        f.town.prices["core:beans"]=6
        self.assertFalse(f.commerce.execute(f.npc,f.town,order,601))
        self.assertEqual(other.wealth,18)
        self.assertEqual(f.town.stocks["core:wood"],1)
        f.town.prices["core:beans"]=4
        self.assertTrue(f.commerce.execute(f.npc,f.town,order,602))
        self.assertEqual(other.wealth,8)
        self.assertEqual(f.h.total_spent,10)
        self.assertEqual(f.town.wealth,10010)
        self.assertEqual(f.npc.inventory,{"core:wood":1})

    def test_unassigned_service_occupies_the_fixture_for_an_hour(self):
        f=self.fixture()
        f.npc.work_assignment_day=0
        tasks=f.activities.plan_work(f.npc,f.town,600)
        f.npc.tasks=tasks[1:]
        f.npc.x,f.npc.y=tasks[0]["x"],tasks[0]["y"]
        for minute in (600,659):
            f.ai.execute_tick(f.npc,f.town,minute,WorldPos(0,0))
            self.assertEqual(f.npc.work_hours_today,0)
        f.ai.execute_tick(f.npc,f.town,660,WorldPos(0,0))
        self.assertEqual(f.npc.work_hours_today,1)
        self.assertFalse(f.npc.inventory)
        self.assertFalse(f.town.stocks)

    def test_existing_cropland_and_idle_labor_required_to_replenish_food(self):
        f=self.fixture()
        f.town.resource_specializations=["farming"]
        f.town.crop_ids=["core:wheat","core:beans"]
        workers,_=f.economy._labor_supply_context(f.town)
        f.economy._build_labor_pool(f.town)
        before=dict(f.town.labor_pool)
        f.town.stocks={"core:wheat":120}
        self.assertFalse(f.economy._food_relief(f.town,workers))
        f.town.stocks={}
        self.assertTrue(f.economy._food_relief(f.town,workers))
        self.assertEqual(sum(before.values()),sum(f.town.labor_pool.values()))
        self.assertLess(f.town.labor_pool["general"],before["general"])
        self.assertFalse(f.town.stocks)
        assignments=f.economy._reserve_labor(f.town,1)
        self.assertEqual({p.id for p,count in assignments if p.occupation=="farmer"},{"core:field_wheat"})
        f.town.resource_specializations=["logging"]
        self.assertFalse(f.economy._food_relief(f.town,workers))

    def test_indexed_wages_require_work_and_cannot_overdraw_market(self):
        f=self.fixture()
        f.households.storage_access=f.access
        f.households.commerce=f.commerce
        f.households.active_carrier=lambda n:True
        f.access.interiors=SimpleNamespace()
        f.npc.work_assignment_day=0
        f.npc.work_hours_today=4
        f.town.wealth=7
        f.town.stocks={"core:beans":3}
        # Keep the indexed wage above the available purse, independent of
        # the population-sensitive quote for this small village.
        f.town.prices["core:beans"]=8
        self.assertGreater(f.economy.trade_price(f.town.uid,"core:beans",True),f.town.wealth)
        f.households._pay_prior_work(f.h,1440)
        f.households._pay_prior_work(f.h,1440)
        self.assertEqual(f.town.wealth,0)
        self.assertEqual(f.npc.wealth,207)
        self.assertEqual(f.h.total_income,7)
