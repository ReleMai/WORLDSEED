"""Named households share a budget across addresses, never an invisible pantry."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from tests import test_npc_production_economy as fixtures
from worldseed.systems import household_meals
from worldseed.systems.household_economy import HouseholdEconomySystem
from worldseed.systems.npc_schedule import daily_schedule
from worldseed.systems.state import ContainerState, LivingWorldState
from worldseed.ui.household import budget_rows


class HouseholdBudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.NPCProductionEconomyTests.setUpClass()
        cls.registry=fixtures.NPCProductionEconomyTests.registry

    def setUp(self):
        self.f=f=fixtures.NPCProductionEconomyTests().fixture()
        f.npc.family_uid="family"
        f.access.interiors=SimpleNamespace(sim=None)
        self.system=system=HouseholdEconomySystem(f.state,b"house",self.registry,f.economy)
        system.storage_access=f.access
        system.commerce=f.commerce
        system.active_carrier=lambda npc:True
        f.ai.attach_households(system)
        self.h=system.sync()[0]

    def test_distinct_addresses_dispatch_only_the_resident_to_their_own_home(self):
        f,h=self.f,self.h
        other=deepcopy(f.npc)
        other.uid="npc:other"
        other.home_id="home:2"
        other.wealth=0
        f.state.npcs[other.uid]=other
        second=ContainerState("pantry:2",3,4,0,other.uid,100000,100000,
                              kind="property",property_id=other.home_id,settlement_id=f.town.uid)
        f.state.containers["second"]=second
        f.home.items={"core:bread":20}
        f.town.stocks={"core:bread":20}
        self.system.sync()
        self.assertCountEqual(h.storage_uids,[second.uid,f.home.uid])
        cash=f.npc.wealth+f.town.wealth
        self.system.plan_procurement(h,600)
        self.system.plan_procurement(h,601)
        self.assertEqual(len(f.state.household_deliveries),1)
        delivery=next(iter(f.state.household_deliveries.values()))
        self.assertEqual((delivery.destination_uid,delivery.carrier_uid),(second.uid,other.uid))
        self.assertTrue(any(t.get("delivery_uid")==delivery.uid for t in other.tasks))
        self.assertEqual(f.town.wealth+f.npc.wealth+other.wealth,cash)
        self.assertEqual(f.home.items["core:bread"],20)
        self.assertEqual(f.town.stocks["core:bread"]+delivery.quantity,20)
        self.assertEqual(h.total_spent,delivery.copper_value)

    def test_single_affordable_meal_goes_to_the_home_that_missed_one(self):
        f,h=self.f,self.h
        other=deepcopy(f.npc)
        other.uid="second"
        other.home_id="zz:last"
        other.wealth=0
        f.state.npcs[other.uid]=other
        second=ContainerState("pantry:2",3,4,0,other.uid,100000,100000,
                              kind="property",property_id=other.home_id,settlement_id=f.town.uid)
        f.state.containers["second"]=second
        f.town.stocks={"core:bread":8}
        self.system.sync()
        self.system._ledger(h,500,"meal",item="core:bread",member=f.npc.uid,source="pack")
        price=f.economy.trade_price(f.town.uid,"core:bread",buy=True)
        f.npc.wealth=price
        self.system.plan_procurement(h,600)
        order,=f.state.household_deliveries.values()
        self.assertEqual((order.destination_uid,order.quantity),(second.uid,1))
        self.assertEqual((self.system.household_wealth(h),h.total_spent),(0,price))
        self.assertEqual(f.town.stocks["core:bread"],7)

    def test_paid_order_waits_for_waking_and_resumes_without_rebilling(self):
        f=self.f
        f.town.stocks={"core:bread":4}
        sleep=next(block for block in daily_schedule(f.npc,self.system.seed) if block.activity=="sleep")
        self.assertEqual(self.system._queue_purchase(self.h,"core:bread",2,sleep.start_minute),2)
        self.assertFalse(f.npc.tasks)
        delivery=next(iter(f.state.household_deliveries.values()))
        self.system.process_overdue(sleep.end_minute)
        self.assertEqual(len(f.npc.tasks),4)
        f.npc.tasks.clear()
        self.system.hourly_update(sleep.end_minute+1)
        self.assertEqual(len(f.npc.tasks),4)
        self.assertEqual(self.h.total_spent,delivery.copper_value)
        self.assertEqual(f.town.stocks["core:bread"],2)
        self.assertEqual(delivery.status,"assigned")
        self.assertFalse(f.home.items)

    def test_pantry_withdrawal_and_seated_consumption_replace_midnight_ration(self):
        f=self.f
        f.npc.hunger=70
        f.home.items={"core:bread":3}
        task=household_meals.pantry_steps(self.system,f.npc,f.town)[-1]
        self.assertFalse(household_meals.take_food(self.system,f.npc,f.town,task,610))
        f.npc.x,f.npc.y=-5,4
        self.assertTrue(household_meals.take_food(self.system,f.npc,f.town,task,620))
        self.assertEqual(f.npc.hunger,70)
        self.assertEqual(f.npc.inventory["core:bread"],1)
        self.assertEqual(f.home.items["core:bread"],2)
        self.assertTrue(household_meals.serve_carried(self.system,f.npc,630))
        self.assertFalse(household_meals.serve_carried(self.system,f.npc,631))
        self.assertEqual(f.npc.hunger,25)
        self.system.daily_update(1440)
        self.assertEqual(f.npc.hunger,25)
        self.assertEqual(f.home.items["core:bread"],2)
        self.assertEqual(self.h.food_shortage,0)
        self.assertTrue(any(r["kind"]=="meal" for r in self.h.ledger))
        restored=LivingWorldState.from_dict(f.state.to_dict())
        self.assertEqual(restored.households[self.h.uid].ledger,self.h.ledger)

    def test_paid_delivery_cannot_be_eaten_in_transit(self):
        f=self.f
        f.town.stocks={"core:bread":2}
        self.system._queue_purchase(self.h,"core:bread",2,600)
        d=next(iter(f.state.household_deliveries.values()))
        self.assertTrue(self.system.pickup_delivery(d.uid,f.npc.uid,610))
        self.assertFalse(household_meals.serve_carried(self.system,f.npc,615))
        self.assertEqual(f.npc.inventory,{"core:bread":2})

    def test_market_meal_requires_arrival_and_full_price(self):
        f=self.f
        f.npc.hunger=75
        f.town.stocks={"core:bread":2}
        price=f.economy.trade_price(f.town.uid,"core:bread",buy=True)
        f.npc.wealth=price-1
        self.assertFalse(household_meals.buy_meal(self.system,f.npc,f.town,600))
        f.npc.wealth=price
        f.npc.x=5
        self.assertFalse(household_meals.buy_meal(self.system,f.npc,f.town,605))
        self.assertEqual(f.npc.hunger,75)
        self.assertEqual(f.town.stocks["core:bread"],2)
        f.npc.x=0
        self.assertTrue(household_meals.buy_meal(self.system,f.npc,f.town,610))
        self.assertEqual(f.npc.hunger,30)
        self.assertEqual(f.town.stocks["core:bread"],1)
        self.assertEqual((f.npc.wealth,f.town.wealth),(0,10000+price))
        self.assertEqual(self.h.total_spent,price)

    def test_reserve_checked_at_pickup_and_trade_counted_once(self):
        f=self.f
        self.h.reserve_days=5
        f.home.items={"core:bread":10}
        steps=f.commerce.plan_surplus(f.npc,f.town,["core:bread"],480)
        self.assertEqual(steps[1]["items"],{"core:bread":5})
        f.home.items["core:bread"]=7
        f.npc.x,f.npc.y=-5,4
        f.npc.tasks=steps[2:]
        self.assertTrue(f.commerce.execute(f.npc,f.town,steps[1],500))
        self.assertEqual(f.home.items["core:bread"],5)
        self.assertEqual(f.npc.inventory["core:bread"],2)
        f.npc.x=f.npc.y=0
        f.npc.tasks=steps[4:]
        self.assertTrue(f.commerce.execute(f.npc,f.town,steps[3],530))
        self.assertFalse(f.commerce.execute(f.npc,f.town,steps[3],531))
        self.assertEqual(f.npc.wealth-200,self.h.total_income)
        self.assertEqual(f.npc.wealth+f.town.wealth,10200)
        self.assertEqual(f.town.stocks["core:bread"],2)

    def test_unsold_refund_waits_for_available_cash(self):
        f=self.f
        self.system.active_carrier=lambda n:False
        f.town.stocks={"core:bread":2}
        self.system._queue_purchase(self.h,"core:bread",2,600)
        d=next(iter(f.state.household_deliveries.values()))
        f.home.capacity_mass_g=0
        f.town.wealth=0
        self.assertEqual(self.system.process_overdue(1500),0)
        self.assertEqual(f.npc.wealth,200-d.copper_value)
        f.town.wealth=d.copper_value
        self.assertEqual(self.system.process_overdue(1501),1)
        self.assertEqual((f.town.wealth,f.npc.wealth),(0,200))
        self.assertEqual(f.town.stocks["core:bread"],2)
        self.system.daily_update(1501+8*1440)
        self.assertNotIn(d.uid,f.state.household_deliveries)

    def test_pantry_filled_after_pickup_keeps_overflow_and_releases_carrier(self):
        f=self.f
        f.town.stocks={"core:bread":2}
        self.assertEqual(self.system._queue_purchase(self.h,"core:bread",2,600),2)
        d=next(iter(f.state.household_deliveries.values()))
        self.assertTrue(self.system.pickup_delivery(d.uid,f.npc.uid,610))
        f.home.capacity_mass_g=self.registry.items["core:bread"].mass_g
        f.npc.x,f.npc.y=-5,4
        f.npc.tasks=f.npc.tasks[-1:]
        f.ai.execute_tick(f.npc,f.town,620,f.commerce.market_position(f.town))
        self.assertFalse(f.npc.tasks)
        self.assertEqual(d.status,"delivered")
        self.assertEqual(f.npc.inventory["core:bread"],1)
        self.assertEqual(f.home.items["core:bread"],1)
        self.assertEqual(f.town.stocks["core:bread"],0)
        self.assertEqual(self.h.total_spent,d.copper_value)
        self.assertEqual(self.h.ledger[-1]["retained"],1)
        self.assertEqual(self.system.process_overdue(1800),0)
        self.assertTrue(household_meals.serve_carried(self.system,f.npc,1801))

    def test_service_wages_and_budget_visibility_are_observational(self):
        f=self.f
        f.npc.occupation="guard"
        for i in range(8):
            f.ai._service_hour(f.npc,60*i)
        self.system._pay_prior_work(self.h,1440)
        self.system._pay_prior_work(self.h,1440)
        self.assertEqual(self.h.total_income,7)
        self.assertEqual(f.town.wealth+f.npc.wealth,10200)
        sim=SimpleNamespace(state=f.state,registry=self.registry,visible_tiles_set={"0,0,0"},
            settlement_physicalization=SimpleNamespace(shell_at=lambda p:None,cell_at=lambda p:None))
        self.assertEqual(budget_rows(sim,f.npc),[])
        f.state.introduced_npcs=[f.npc.uid]
        f.state.discovered_npcs=[f.npc.uid]
        before=deepcopy(f.state.to_dict())
        self.assertIn("7c earned",dict(budget_rows(sim,f.npc))["Household totals"])
        self.assertEqual(f.state.to_dict(),before)
        sim.visible_tiles_set.clear()
        self.assertFalse(budget_rows(sim,f.npc))
