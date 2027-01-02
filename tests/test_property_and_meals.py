"""Physical sales, tenant protections, rent settlement and cooked meal grades."""
from copy import deepcopy
from itertools import product
import sys
from types import SimpleNamespace as NS
import unittest

from tests.test_dev85_party import training_ground
from tests.test_family_kinship import fixture
from tests import test_phase4_professions as work
from tools.blood_terrain.kinship import kinship_batches
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import BuyCommand, ConverseCommand, SellCommand
from worldseed.systems import household_meals, land_titles, meal_quality as meals, real_estate
from worldseed.systems.artifacts import ArtifactSystem, transfer_inventory_metadata
from worldseed.systems.civics import CivicsSystem
from worldseed.systems.economy import EconomySystem
from worldseed.systems.family_estates import EstateLedger
from worldseed.systems.family_rules import LEASE, evaluate
from worldseed.systems.food import CookingSystem, NutritionSystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.personal_trade import COIN
from worldseed.systems.state import (ContainerState, DoorSecurityState, HouseholdState, LivingWorldState,
                                     PhysicalKeyState, PropertyState, SettlementState)


def building(function="residence"):
    return NS(uid="structure:test", entrance=(9, 9), footprint=[(9, 9)], condition=100,
              interior_area=10, destroyed=False, function=function)


def business():
    sim = fixture((30, 24))
    sim.civics = CivicsSystem(sim.state, b"accounts", HistorySystem(sim.state))
    sim.site = building("smithy")
    sim.plan = NS(structures=[sim.site], rooms=[], parcels=[])
    sim.civics.attach_settlement_physicalization(NS(skeleton_for=lambda _: sim.plan))
    for n in sim.actors:
        n.workplace_id = sim.site.uid
        n.wealth = 80
    sim.town.property_owners[sim.site.uid] = "player"
    return sim


class PropertyTests(unittest.TestCase):
    def setUp(self):
        sim, resident, seller, self.db = training_ground(self)
        self.sim, self.seller, self.resident = sim, seller, resident
        s = sim.state
        town = self.town = s.settlements["t"] = SettlementState("t", "Vale", 0, 0, 9, 9, 30, "", "", "")
        s.discovered_settlements = s.visited_settlements = ["t"]
        resident.settlement_id = seller.settlement_id = "t"
        seller.occupation = "merchant"
        self.pack = sim.entities.get(1, Inventory)
        self.pack.add(COIN, 500)
        site = self.site = building()
        plan = NS(structures=[site], parcels=[])
        sim.settlement_physicalization.skeleton_for = lambda _: plan
        self.prop = s.properties[site.uid] = PropertyState(site.uid, "t", "home", "t", 120, 4, 3)
        town.property_owners[site.uid] = "t"
        self.door = s.door_security["d"] = DoorSecurityState(
            "d", "t", site.uid, 9, 9, owner_uid="t", lock_uid="lock:d", locked=True)
        s.physical_keys["k"] = PhysicalKeyState("k", "lock:d", "t")
        self.box = s.containers["9,9,0"] = ContainerState(
            "box", 9, 9, 0, "t", 50000, 50000, kind="property", property_id=site.uid, settlement_id="t")

    def offer(self, action):
        return next(o for o in land_titles.offers(self.sim, self.seller) if o.action == action)

    def execute(self, offer):
        return self.sim.execute(ConverseCommand(1, self.seller.uid, offer.action, offer.token, offer.price)).chat_reply

    def test_property_map_marks_the_same_home_after_payment(self):
        from worldseed.ui.property_maps import land
        from worldseed.ui.session import RouteState
        def first():
            state = RouteState("deeds","",payload=dict(deeds=land_titles.offers(self.sim,self.seller)))
            return land(self.sim,self.seller,state)[1][0]
        self.assertFalse(first()[-1])
        self.execute(self.offer("buy_building"))
        self.assertTrue(first()[-1])
        self.assertIn("Your home",first())
        self.assertIn("value",first()[-2])

    def test_vacant_sale_updates_real_doors_fixtures_and_keys_without_repairing_locks(self):
        self.door.picked = True
        before = deepcopy(self.sim.state.to_dict())
        quote = self.offer("buy_building")
        self.assertEqual(before, self.sim.state.to_dict())
        self.site.destroyed = True
        self.assertIn("changed", self.execute(quote))
        self.site.destroyed = False
        total = self.pack.count(COIN) + self.town.wealth
        self.assertIn("title is yours", self.execute(quote))
        self.assertIn("changed", self.execute(quote))
        self.assertTrue(self.sim.property_security.authorized_player(self.door))
        self.assertTrue(self.door.picked)
        self.assertEqual((self.prop.owner_uid, self.box.owner,
                          self.sim.state.physical_keys["k"].owner_uid), ("player",)*3)
        self.assertIn("residence", str(land_titles.deed_summary(self.sim, self.town)))
        sale = self.offer("sell_building")
        self.box.items["core:bread"] = 3
        self.assertIn("changed", self.execute(sale))
        self.box.items.clear()
        self.assertIn("town holds", self.execute(sale))
        self.assertFalse(self.sim.property_security.authorized_player(self.door))
        self.assertEqual(total, self.pack.count(COIN) + self.town.wealth)

    def test_market_purchase_resale_and_sqlite_grade_ceiling(self):
        state = self.sim.state
        item = "core:bread"
        self.town.stocks[item] = 3
        self.town.wealth = 500
        meals.mark(state, self.town.uid, item, 1, 95)
        meals.mark(state, self.town.uid, item, 1, 27)
        cash = self.town.wealth + self.pack.count(COIN)
        self.sim._buy(BuyCommand(1, self.town.uid, item, 2))
        self.assertEqual(list(meals.portions(state, "player", item, 2)), [(95,1), (27,1)])
        self.sim._sell(SellCommand(1, self.town.uid, item))
        self.assertEqual(meals.next_grade(state, self.town.uid, item), 95)
        self.assertEqual(meals.next_grade(state, "player", item), 27)
        self.assertEqual(cash, self.town.wealth + self.pack.count(COIN))
        def save():
            self.db.save_state(turn=1, tile_deltas={}, player_id=1, position=self.sim.player_pos,
                               inventory=self.pack.items, sim_state=state.to_dict())
            return self.db.verify()
        self.assertEqual(save(), [])
        meals.mark(state, "player", item, 1, 96)
        self.assertIn("meal grade count exceeds inventory: player core:bread", save())

    def test_lease_expires_exactly_without_keys_or_ownership(self):
        start = self.sim.clock.minute
        self.assertIn("30 days", self.execute(self.offer("lease_home")))
        self.assertEqual(self.prop.leased_until, start + 30*1440)
        self.assertTrue(self.sim.property_security.authorized_player(self.door))
        self.assertEqual((self.door.owner_uid, self.box.owner), ("t", "t"))
        self.assertFalse(land_titles.offers(self.sim, self.seller))
        raw = self.sim.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).properties[self.prop.uid].leased_until,
                         self.prop.leased_until)
        self.sim.state.clock_minute = self.prop.leased_until
        self.assertFalse(self.sim.property_security.authorized_player(self.door))

    def test_occupied_sale_preserves_tenant_storage_and_rent_is_collected_once(self):
        self.resident.home_id = self.prop.uid
        self.prop.occupants = [self.resident.uid]
        self.resident.wealth = 80
        self.box.items = {"core:bread": 3}
        self.execute(self.offer("buy_building"))
        self.assertEqual(self.box.owner, self.resident.uid)
        self.assertTrue(self.sim.property_security.authorized_actor(self.door, self.resident.uid))
        before = self.pack.count(COIN) + self.resident.wealth
        real_estate.pay_rent(self.sim.state, self.town, self.prop, self.resident, 1, 4)
        rent = self.offer("collect_rent")
        self.assertEqual(self.prop.rent_balance, 4)
        self.assertIn("settled", self.execute(rent))
        self.assertIn("changed", self.execute(rent))
        self.assertEqual(self.pack.count(COIN) + self.resident.wealth, before)
        self.assertEqual((self.prop.rent_balance, self.box.items), (0, {"core:bread": 3}))


class CommercialTests(unittest.TestCase):
    def test_workplace_purchase_inherits_once_and_has_a_real_price(self):
        sim = business()
        sim.town.property_owners[sim.site.uid] = sim.town.uid
        sim.civics.ensure_settlement("t")
        rich, child = sim.actors
        rich.wealth = 1000
        total = sim.town.wealth + sum(n.wealth for n in sim.actors)
        ledger = EstateLedger(sim.state, HistorySystem(sim.state))
        sale, flow, civic = real_estate.accounts(sim.state, sim.town, sim.plan, sim.actors, 10, ledger, evaluate)
        self.assertGreater(sale, 0)
        self.assertEqual(flow, civic)
        self.assertEqual(sim.town.property_owners[sim.site.uid], rich.uid)
        rich.children = [child.uid]
        rich.alive = False
        ledger.settle(rich, 20)
        self.assertEqual(sim.town.property_owners[sim.site.uid], child.uid)
        self.assertEqual(total, sim.town.wealth + child.wealth)

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_blood_quotes_and_posted_accounts_have_exact_parity(self):
        sim, expected = business(), business()
        expected.civics.monthly_update(43200)
        rows = [v for row in product((1, 8, 101), (0, 20, 21, 49, 100), (0, 12, 15, 16, 10000),
                                    (0, 39, 40, 100)) for v in row]
        with terrain_worker() as client, kinship_batches(sim, client, verify=True) as stats:
            sim.civics._lease_decision(LEASE, rows)
            sim.civics.monthly_update(43200)
        self.assertEqual((stats["verified"], stats["lease"], stats["errors"], stats["fallback"]), (2, 2, 0, 0))
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
        self.assertGreater(sim.state.properties[sim.site.uid].rent_balance, 0)


class MealTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def kitchen(self):
        state, town, npc, _, _, _, goods, _, professions, store = work.Phase4ProfessionTests.make(
            self, "cook", "core:hearth_roast", piece_id="core:house_hearth_piece")
        store.items["core:meat"] = 1
        task = next(t for t in professions.plan_work(npc, town, 30) if t.get("on_complete") == "profession_process")
        npc.inventory = {"core:meat": 1}
        npc.skills["cooking"] = 10
        town.founding_prosperity = 100
        town.council["craft"] = 48
        state.activity_reservations[task["reservation_uid"]].metadata["work_bonus"] = 9
        economy = EconomySystem(state, self.registry, b"cook", HistorySystem(state))
        professions.commerce = NS(economy=economy)
        return NS(state=state, town=town, npc=npc, goods=goods, store=store, professions=professions,
                  economy=economy, task=task)

    def test_workshop_sells_mixed_grade_runs_in_order_and_cannot_overdraw_market(self):
        k = self.kitchen()
        item = "core:bread"
        k.npc.inventory = {item:3}
        meals.mark(k.state, k.npc.uid, item, 1, 92)
        meals.mark(k.state, k.npc.uid, item, 1, 20)
        k.town.prices[item] = 12
        k.town.wealth = 24
        cash = k.town.wealth + k.npc.wealth
        commerce = NPCCommerceSystem(k.state, self.registry, k.economy, k.goods, None, None)
        sale = dict(action="commerce_sell", items={item:3})
        self.assertTrue(commerce.execute(k.npc, k.town, sale, 60))
        self.assertFalse(commerce.execute(k.npc, k.town, sale, 60))
        self.assertEqual((k.town.wealth, k.town.stocks[item], k.npc.inventory[item]), (1, 2, 1))
        self.assertEqual(cash, k.town.wealth + k.npc.wealth)
        self.assertEqual(list(meals.portions(k.state, k.town.uid, item, 2)), [(92, 1), (20, 1)])
        self.assertIsNone(meals.next_grade(k.state, k.npc.uid, item))

    def test_cooked_units_survive_partial_deposits_sale_save_and_consumption(self):
        k = self.kitchen()
        self.assertTrue(k.professions.complete_process(k.npc, k.town, k.task, 60))
        self.assertFalse(k.professions.complete_process(k.npc, k.town, k.task, 60))
        item = "core:cooked_meat"
        quality = meals.next_grade(k.state, k.npc.uid, item)
        self.assertGreaterEqual(quality, 90)
        k.npc.inventory[item] += 1
        meals.mark(k.state, k.npc.uid, item, 1, 28)
        k.goods.deposit(k.npc, k.store, 61, items={item:1})
        self.assertEqual(meals.next_grade(k.state, "container:"+k.store.uid, item), quality)
        k.goods.return_to_settlement(k.town, k.store, 62, items={item:1})
        self.assertEqual(meals.next_grade(k.state, k.town.uid, item), quality)
        k.town.stocks[item] -= 1
        transfer_inventory_metadata(k.state, self.registry, {item:1}, k.town.uid, "player", 63, "market")
        restored = LivingWorldState.from_dict(k.state.to_dict())
        self.assertEqual(ArtifactSystem(restored, self.registry, b"").trade_quote(item, "player", 2, 10), (25, ()))
        vitals = Vitals(hunger=100)
        NutritionSystem(restored, self.registry).consume_item(item, vitals, 65)
        self.assertEqual(vitals.hunger, 100-self.registry.items[item].nutrition-6)
        self.assertNotIn("player", restored.meal_grades)
        self.assertIn("28", restored.meal_grades[k.npc.uid][item])

    def test_npc_consumes_meal_grades_once_and_records_actual_calories(self):
        sim = fixture((30,))
        n = sim.actors[0]
        n.family_uid = "h"
        sim.state.households["h"] = HouseholdState("h", "t", [n.uid])
        n.hunger = 90
        n.inventory = {"core:bread":1}
        meals.mark(sim.state, n.uid, "core:bread", 1, 95)
        rows = []
        system = NS(state=sim.state, registry=self.registry, foods=("core:bread",),
                    _ledger=lambda h, minute, kind, **data: rows.append(data))
        self.assertTrue(household_meals.serve_carried(system, n, 10))
        self.assertFalse(household_meals.serve_carried(system, n, 11))
        self.assertEqual(rows[0]["calories"], self.registry.items["core:bread"].calories)
        self.assertEqual(rows[0]["meal_grade"], 95)
        self.assertFalse(sim.state.meal_grades)

    def test_prepared_quality_legacy_defaults_and_invalid_grades(self):
        state = LivingWorldState()
        state.player_skills["cooking"] = 10
        nutrition = NutritionSystem(state, self.registry)
        cooking = CookingSystem(state, self.registry, nutrition)
        meal = cooking.preview_meal("core:stew", ["core:raw_game_meat", "core:carrot", "core:turnip"], 100)
        self.assertGreaterEqual(meal.quality, 90)
        meal.uid = "meal:test"
        state.prepared_meals[meal.uid] = meal
        raw = state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).prepared_meals[meal.uid].quality, meal.quality)
        del raw["meal_grades"], raw["prepared_meals"][meal.uid]["quality"]
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.prepared_meals[meal.uid].quality, 50)
        self.assertFalse(restored.meal_grades)
        raw["meal_grades"] = {"player":{"core:bread":{"110":1}}}
        raw["prepared_meals"][meal.uid]["quality"] = False
        issues = validate_sim_state(raw)
        self.assertTrue(any("meal grade" in i for i in issues))
        self.assertTrue(any("meal quality" in i for i in issues))

    def test_verifier_rejects_overstated_storage_and_aggregate_grades(self):
        k = self.kitchen()
        item = "core:bread"
        for owner, inventory in ((k.npc.uid, k.npc.inventory), (k.town.uid, k.town.stocks),
                                 ("container:"+k.store.uid, k.store.items)):
            inventory[item] = 1
            meals.mark(k.state, owner, item, 1, 90)
            self.assertFalse(meals.validate(k.state.to_dict()))
            inventory[item] = 0
            self.assertIn("grade count exceeds inventory", str(validate_sim_state(k.state.to_dict())))
            inventory[item] = 1

    @unittest.skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_blood_cook_matches_full_python_batch(self):
        sim, expected = self.kitchen(), self.kitchen()
        self.assertTrue(expected.professions.complete_process(expected.npc, expected.town, expected.task, 60))
        with terrain_worker() as client, markets_batches(sim, client, verify=True) as stats:
            self.assertTrue(sim.professions.complete_process(sim.npc, sim.town, sim.task, 60))
        self.assertEqual((stats["verified"], stats["workmanship"], stats["errors"], stats["fallback"]), (1, 1, 0, 0))
        self.assertEqual(sim.state.to_dict(), expected.state.to_dict())
