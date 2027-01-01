"""Commercial property, private stock, credit and goods change hands exactly once."""
from collections import defaultdict
from types import SimpleNamespace
from unittest import TestCase, skipUnless
import sys

from tests import test_blood_markets as region
from tests import test_dev80_freight as roads
from tests import test_npc_production_economy as workers
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.persistence.validation import validate_sim_state
from worldseed.core.coords import WorldPos
from worldseed.systems import grain_relief, merchant_counters, npc_portals, personal_trade
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.npc_home_storage import NPCStorageAccess
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem
from worldseed.systems.regional_markets import CHARTER, RELIEF, WORKMANSHIP, calculate
from worldseed.systems.state import ContainerState, LivingWorldState, NPCState

HELMET = "core:steel_helmet"
WOOD = "core:wood"
BREAD = "core:bread"


class MarketLifeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        workers.NPCProductionEconomyTests.setUpClass()
        cls.registry = workers.NPCProductionEconomyTests.registry

    def market(self):
        f = workers.NPCProductionEconomyTests().fixture()
        merchant = NPCState("npc:shop", "Gia", 26, "merchant", [], 0, 1, 0, f.town.uid, "",
                            wealth=180, workplace_id="booth", skills={"trading":8})
        f.state.npcs[merchant.uid] = merchant
        f.town.property_owners["booth"] = merchant.uid
        f.merchant = merchant
        f.town.prices = {WOOD: 10, BREAD: 6}
        f.bin = ContainerState("box", 0, 1, 0, merchant.uid, 50000, 50000, kind="property",
                               property_id="booth", settlement_id=f.town.uid)
        f.state.containers["bin"] = f.bin
        f.physical.structure_by_id = lambda uid: SimpleNamespace(
            uid=uid, function="market", building_form="street_stall", footprint=[(0,1)], destroyed=False)
        return f

    def test_merchant_bid_carry_retail_and_store_conserve_goods_and_cash(self):
        f = self.market()
        f.npc.inventory = {WOOD:3}
        cash = f.npc.wealth + f.town.wealth + f.merchant.wealth
        sale = dict(action="commerce_sell", items={WOOD:3}, street_counter="booth")
        self.assertTrue(f.commerce.execute(f.npc, f.town, sale, 600))
        self.assertFalse(f.commerce.execute(f.npc, f.town, sale, 600))
        self.assertEqual((f.merchant.inventory[WOOD], f.town.stocks[WOOD]), (1, 2))
        self.assertLess(f.merchant.wealth, 180)
        f.goods.deposit(f.merchant, f.bin, 601, items={WOOD:1})
        self.assertEqual(f.bin.items, {WOOD:1})
        f.npc.x = -9
        f.town.stocks[WOOD] = 0  # The last available lot is private.
        walk = f.commerce.plan_inputs(f.npc, f.town, {WOOD:1}, 602)
        self.assertEqual(walk[-1]['street_counter'], 'booth')
        f.npc.tasks = walk
        f.ai.interiors = f.ai.property_security = object()
        f.ai.world.settlement_plan_version = 18
        npc_portals.plan_visit(f.ai, f.npc, f.town, 602)
        self.assertNotIn("interior_visit_door_uid", walk[0])
        f.npc.x = 0
        self.assertTrue(f.commerce.execute(f.npc, f.town, walk[-1], 603))
        self.assertFalse(f.bin.items)
        self.assertEqual((f.npc.inventory[WOOD], f.town.stocks[WOOD]), (1, 0))
        self.assertEqual(cash, f.npc.wealth+f.town.wealth+f.merchant.wealth)
        self.assertEqual(list(f.state.market_transactions.values())[-1].counterparty_uid, f.merchant.uid)

    def test_closed_counter_wont_sell_or_replenish_remote_stock(self):
        f = self.market()
        f.bin.items = {WOOD:2}
        f.town.stocks = {WOOD:12, BREAD:100}
        f.merchant.x = 9
        self.assertEqual(merchant_counters.quotes(f.commerce, f.npc, f.town, {WOOD}), {})
        merchant_counters.restock(f.commerce, f.merchant, f.town, 603)
        self.assertEqual(f.merchant.wealth, 180)
        f.merchant.x = 0
        f.town.property_owners["booth"] = "player"
        self.assertEqual(merchant_counters.quotes(f.commerce, f.npc, f.town, {WOOD}), {})

    def test_player_can_buy_only_a_reachable_owned_counter_lot(self):
        from tests.test_dev85_party import training_ground
        from worldseed.entities.components import Inventory
        sim, _, n, _ = training_ground(self)
        home = self.market()
        town = home.town
        sim.state.settlements[town.uid] = town
        n.settlement_id, n.occupation, n.workplace_id = town.uid, "merchant", "booth"
        town.property_owners["booth"] = n.uid
        n.inventory, n.wealth = {}, 150
        bin = home.bin
        bin.x, bin.y, bin.owner, bin.items = n.x, n.y, n.uid, {BREAD: 2}
        sim.state.containers["bin"] = bin
        inventory = sim.entities.get(sim.player_id, Inventory)
        inventory.add(personal_trade.COIN, 100)
        before = sim.state.to_dict()
        offer, = personal_trade.offers(sim, n, "buy")
        self.assertEqual(before, sim.state.to_dict())
        cmd = SimpleNamespace(subject="buy", item_id=offer.item, copper=offer.price)
        bin.x += 5
        self.assertIn("changed", personal_trade.exchange(sim, n, cmd))
        bin.x -= 5
        coins = inventory.count(personal_trade.COIN)+n.wealth
        count = inventory.count(BREAD)
        personal_trade.exchange(sim, n, cmd)
        self.assertEqual(inventory.count(BREAD), count+1)
        self.assertEqual(bin.items, {BREAD:1})
        self.assertEqual(coins, inventory.count(personal_trade.COIN)+n.wealth)

    def test_two_wagons_deliver_more_goods_competing_merchants_share_no_purse(self):
        f = roads.FreightTests()
        f.registry = self.registry
        f.setUp()
        f.b.council = {"trade":25, "craft":25, "watch":25, "commons":25}
        f.state.npcs["b"] = NPCState("b","B",32,"merchant",[],10,10,0,"V","F",
                                     skills={"trading":9}, wealth=170)
        total = f.totals()
        f.e.start_caravans(120)
        c, = f.traveling()
        self.assertEqual(c.sponsor_uid, "b")
        self.assertGreater(sum(c.goods.values()), 36)
        self.assertEqual(total, f.totals())
        self.assertEqual(validate_sim_state(f.state.to_dict()), [])
        f.e.process_caravans(c.arrive_minute)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        self.assertEqual(total, f.totals())
        self.assertGreater(f.a.stocks[roads.PICK], 0)

    def returning_wagon(self):
        f = roads.FreightTests()
        f.registry = self.registry
        f.setUp()
        f.b.council = {"trade":25, "craft":25, "watch":25, "commons":25}
        f.b.stocks = {roads.PICK:72}
        f.artifact = ArtifactSystem(f.state, self.registry, b"ties").create(
            roads.PICK, "maker", 10, quality_hint=92, owner=f.b.uid)
        f.state.trade_routes["line:b"].waypoints = ["1,0", "0,0"]
        f.e.start_caravans(120)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        f.wagon, = f.traveling()
        self.assertEqual(f.artifact.owner, f.wagon.uid)
        f.merchant = NPCState("buyer", "Lee", 25, "merchant", [], 3, 1, 0, "V", "F",
                              wealth=1800, workplace_id="stall")
        f.state.npcs["buyer"] = f.merchant
        f.a.property_owners["stall"] = "buyer"
        f.bin = ContainerState("crib", 2, 1, 0, "buyer", 30000, 30000, kind="property",
                               property_id="stall", settlement_id="V")
        f.state.containers["crib"] = f.bin
        f.stall = SimpleNamespace(uid="stall", entrance=(3,0), footprint=[(3,1),(2,1)],
                                  function="market", destroyed=False, enclosed=False,
                                  building_form="street_stall")
        f.road = SimpleNamespace(blocked=False, condition=100, surface="earth", polyline=[(x,0) for x in range(4)])
        f.physical = p = f.sim.settlement_physicalization
        p.active_settlement_ids = ("V",)
        p.market_points = {"V":WorldPos(0,0,0)}
        p.skeleton_for = lambda town: SimpleNamespace(roads=[f.road])
        p.structure_by_id = lambda uid: f.stall
        goods = SettlementPhysicalGoodsSystem(f.state, self.registry)
        access = NPCStorageAccess(f.state, None, p, None, goods)
        f.commerce = NPCCommerceSystem(f.state, self.registry, f.e, goods, p, access)
        return f

    def test_charter_supplies_attended_stall_then_resells_same_tool(self):
        f = self.returning_wagon()
        total = f.totals()
        item = roads.PICK
        cash = f.merchant.wealth
        price = f.e._import_price(f.a, item)
        due, uid = f.wagon.arrive_minute, f.wagon.uid
        f.e.process_caravans(due)
        f.e.process_caravans(due)
        self.assertEqual(f.merchant.wealth, cash-price)
        self.assertEqual(f.bin.items, {item:1})
        self.assertEqual(f.artifact.owner, "container:crib")
        self.assertEqual(list(f.state.market_transactions.values())[-1].counterparty_uid, uid)
        after = f.totals()
        after.update(f.bin.items)
        self.assertEqual(total, after)
        self.assertEqual(validate_sim_state(f.state.to_dict()), [])
        self.assertEqual(LivingWorldState.from_dict(f.state.to_dict()).artifacts[f.artifact.uid], f.artifact)
        customer = NPCState("smith", "Fen", 22, "smith", [], 3, 0, 0, "V", "F", wealth=1800)
        f.state.npcs[customer.uid] = customer
        order = dict(action="commerce_buy", items={item:1}, street_counter="stall")
        self.assertTrue(f.commerce.execute(customer, f.a, order, due+1))
        self.assertEqual(f.artifact.owner, customer.uid)
        self.assertFalse(f.bin.items)
        self.assertEqual(customer.inventory, {item:1})
        self.assertFalse(f.commerce.execute(customer, f.a, order, due+2))

    def test_charter_preserves_public_cargo_when_counter_cannot_receive(self):
        for reason in ("inactive", "blocked", "broken", "unattended", "enclosed", "destroyed", "family",
                       "sponsor", "insolvent", "full", "stolen", "already_stocked", "sold_out"):
            with self.subTest(reason=reason):
                f = self.returning_wagon()
                if reason == "inactive": f.physical.active_settlement_ids = ()
                if reason == "blocked": f.road.blocked = True
                if reason == "broken": f.road.condition = 0
                if reason == "unattended": f.merchant.x += 5
                if reason == "enclosed": f.stall.enclosed = True
                if reason == "destroyed": f.stall.destroyed = True
                if reason == "family": f.merchant.family_uid = f.state.npcs["tr"].family_uid = "family"
                if reason == "sponsor": f.wagon.sponsor_uid = "buyer"
                if reason == "insolvent": f.merchant.wealth = 2
                if reason == "full": f.bin.capacity_mass_g = 0
                if reason == "stolen": f.bin.owner = "player"
                if reason == "already_stocked": f.bin.items[roads.PICK] = 1
                if reason == "sold_out":
                    f.sim.clock.minute = f.wagon.arrive_minute - 5
                    unit = roads.trade_quote(f.sim, f.wagon.uid, roads.PICK, True)
                    sold = roads.trade_caravan(f.sim, f.wagon.uid, roads.PICK,
                                               f.wagon.goods[roads.PICK], True, unit)
                    self.assertIn("Purchased", sold)
                    self.assertFalse(f.wagon.goods)
                expected = dict(f.bin.items)
                count = f.wagon.goods.get(roads.PICK, 0)
                f.e.process_caravans(f.wagon.arrive_minute)
                self.assertEqual(f.bin.items, expected)
                self.assertEqual(f.a.stocks.get(roads.PICK, 0), count)
                self.assertEqual(f.artifact.owner, "V" if count else "player")

    def test_farm_to_city_mill_bakery_and_back_on_next_charter(self):
        f = roads.FreightTests()
        f.registry = self.registry
        f.setUp()
        wheat, rusk = "core:wheat", "core:twice_baked_rusk"
        f.a.resource_specializations = ["farming"]
        f.a.stocks, f.b.stocks = {wheat:400}, {}
        copper = f.totals()[roads.COPPER]
        f.e.start_caravans(120)
        first, = f.traveling()
        self.assertGreaterEqual(first.goods[wheat], 32)
        f.e.process_caravans(first.arrive_minute)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        for process in ("core:grain_milling", "core:bread_baking", "core:npc_expansion_craft_twice_baked_rusk"):
            self.assertEqual(f.e._run_process(f.b, self.registry.settlement_processes[process], 16), 16)
        self.assertEqual(f.b.stocks[rusk], 48)
        f.e._build_labor_pool(f.a)
        f.e.start_caravans(5*1440)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        delivery, = f.traveling()
        self.assertGreater(delivery.goods[rusk], 0)
        self.assertNotIn(rusk, f.a.stocks)
        f.e.process_caravans(delivery.arrive_minute)
        self.assertGreater(f.a.stocks[rusk], 0)
        self.assertEqual(f.a.stocks[rusk]+f.b.stocks[rusk], 48)
        self.assertEqual(f.a.stocks[wheat]+f.b.stocks[wheat], 368)
        self.assertEqual(copper, f.totals()[roads.COPPER])

    def test_famine_relief_rechecks_funds_pending_and_road(self):
        sim = region.fixture(self.registry)
        state, market = sim.state, sim.economy
        a,b,c = state.settlements.values()
        a.stocks, b.stocks = {BREAD:125}, {BREAD:125}
        c.food_stress, c.wealth = 85, 0
        c.prices = {BREAD:10}
        faction = state.factions[c.faction_id]
        faction.treasury = 1600
        state.route_infrastructure["roadA"].blocked = True
        busy, committed = set(), defaultdict(int)
        grain_relief.dispatch(market, busy, committed, 0)
        trip, = state.caravans.values()
        self.assertEqual((trip.origin, trip.goods), (b.uid, {BREAD:20}))
        self.assertEqual((c.wealth, faction.treasury), (200,1400))
        self.assertEqual(a.stocks[BREAD]+b.stocks[BREAD]+trip.goods[BREAD], 250)
        self.assertEqual(committed[c.uid], 200)
        trip.guards = 30
        market.process_caravans(trip.arrive_minute)
        self.assertEqual(c.stocks[BREAD], 20)
        self.assertEqual((c.wealth, b.wealth, faction.treasury), (0,5200,1400))

    def smith(self, rank):
        f = workers.NPCProductionEconomyTests().fixture("smith","core:workshop_steel_helmet","core:forge_piece")
        f.npc.inventory = {"core:steel_billet":1,"core:hide":1}
        f.town.knowledge = ["tech:steelmaking"]
        f.town.founding_population = 400
        f.town.founding_prosperity = 100
        f.town.council = {"craft":50}
        f.npc.skills["smithing"] = rank
        return f

    def forge(self, f):
        steps = f.professions.plan_work(f.npc, f.town, 600)
        order = next(t for t in steps if t["kind"] == "activity")
        f.state.activity_reservations[order["reservation_uid"]].status = "completed"
        self.assertTrue(f.professions.complete_process(f.npc, f.town, order, 830))
        self.assertFalse(f.professions.complete_process(f.npc, f.town, order, 831))
        self.assertEqual(f.npc.inventory, {HELMET:1})
        gear, = f.state.artifacts.values()
        f.goods.deposit(f.npc, f.home, 840, items={HELMET:1})
        self.assertEqual(gear.owner, "container:"+f.home.uid)
        f.goods.withdraw(f.npc, f.home, 855, items={HELMET:1})
        self.assertEqual(gear.owner, f.npc.uid)
        task = dict(action="commerce_sell", items={HELMET:1})
        self.assertTrue(f.commerce.execute(f.npc, f.town, task, 865))
        self.assertEqual(gear.owner, f.town.uid)
        self.assertEqual(f.town.stocks, {HELMET:1})
        return gear

    def test_masterwork_preserves_identity_across_storage_sale_and_reload(self):
        f = self.smith(10)
        gear = self.forge(f)
        self.assertGreaterEqual(gear.quality, 90)
        apprentice = self.smith(1)
        apprentice.town.council = {}
        apprentice.town.founding_prosperity = 18
        ordinary = self.forge(apprentice)
        self.assertLess(ordinary.quality, 50)
        self.assertEqual(ordinary.components["gear"]["origin"], "craft")
        self.assertEqual(ordinary.name, ordinary.components["gear"]["base"])
        self.assertEqual(gear.components["gear"]["origin"], "craft")
        self.assertIn(gear.components["gear"]["base"], gear.name)
        self.assertIn(f.town.name, gear.name)
        loaded = LivingWorldState.from_dict(f.state.to_dict())
        self.assertEqual(loaded.artifacts[gear.uid], gear)

    @skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_native_grading_bidding_and_famine_match_python(self):
        f = self.smith(10)
        with terrain_worker(require_full=True) as client, markets_batches(f, client, True) as stats:
            for mode, rows in (
                (CHARTER, [(i%241, i%11, i%101, i%6, i%90) for i in range(500)]),
                (RELIEF, [(i, 200, i%73, i*i, 1+i%140, 60+i%41, i%6, i%90, i%96) for i in range(500)]),
                (WORKMANSHIP, [(i%11, i%10, i%101, i%7, i%101, i%9) for i in range(500)])):
                self.assertEqual(f.economy.regional_calculation(mode, rows), calculate(mode, rows))
            self.forge(f)
        reference = self.smith(10)
        self.forge(reference)
        self.assertEqual(reference.state.to_dict(), f.state.to_dict())
        self.assertEqual((stats["verified"],stats["fallback"],stats["errors"]), (4,0,0))
