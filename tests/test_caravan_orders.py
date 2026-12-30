"""Freight claims follow paid goods across travel, interruption, resale and reload."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import sys
from unittest import TestCase, skipUnless
from unittest.mock import patch

from tests import test_dev80_freight as roads
from tests.test_ui_rc2 import _fake_term
from tools.blood_terrain.interior_paths import interior_batches, movement_batches
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import FreightOrderCommand
from worldseed.systems import caravan_orders as orders, caravan_customer as desk, caravan_consignments as consign
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.ai import NPCSystem
from worldseed.systems.caravan_order_state import LIFETIME, reserved
from worldseed.systems.guilds import guild_lines
from worldseed.systems.interior_state import InteriorPlan, InteriorFurniture, InteriorActor, InteriorRect
from worldseed.systems.interiors import InteriorSystem
from worldseed.systems.npc_commerce import NPCCommerceSystem
from worldseed.systems.npc_home_storage import NPCStorageAccess
from worldseed.systems.physical_goods import SettlementPhysicalGoodsSystem
from worldseed.systems.regional_markets import SOURCING, calculate
from worldseed.systems.state import ContainerState, DoorSecurityState, LivingWorldState, NPCState
from worldseed.ui.caravan_exchange import exchange
from worldseed.ui.freight import choose
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.town_accounts import town_accounts

SEED = "core:wheat_seed"
TOOL = "core:iron_pick"


class FreightOrderTests(TestCase):
    @classmethod
    def setUpClass(cls):
        roads.FreightTests.setUpClass()
        cls.registry = roads.FreightTests.registry

    def market(self):
        f = roads.FreightTests()
        f.setUp()
        f.b.council = {"trade":25, "craft":25, "watch":25, "commons":25}
        f.b.stocks = {SEED:120}
        f.state.trade_routes["line:b"].waypoints = ["1,0", "0,0"]
        f.farmer = NPCState("farmer", "Ash", 25, "farmer", [], 0, 0, 0, "V", "F", wealth=100)
        f.state.npcs["farmer"] = f.farmer
        f.merchant = f.state.npcs["tr"]
        f.merchant.x, f.merchant.y, f.merchant.workplace_id = 3, 1, "stall"
        f.a.property_owners["stall"] = f.merchant.uid
        f.bin = ContainerState("box", 2, 1, 0, f.merchant.uid, 60000, 60000, kind="property",
                               property_id="stall", settlement_id="V")
        f.state.containers["box"] = f.bin
        f.stall = SimpleNamespace(uid="stall", entrance=(3,0), footprint=[(3,1),(2,1)],
                                  function="market", destroyed=False, enclosed=False,
                                  building_form="street_stall")
        f.road = SimpleNamespace(blocked=False, condition=100, surface="earth", polyline=[(x,0) for x in range(4)])
        f.physical = p = f.sim.settlement_physicalization
        p.active_settlement_ids = ("V",)
        p.market_points = {"V":WorldPos(0,0,0)}
        p.destination_for_function = lambda uid, roles: p.market_points.get(uid)
        p.skeleton_for = lambda town: SimpleNamespace(roads=[f.road])
        p.structure_by_id = lambda uid: f.stall
        goods = SettlementPhysicalGoodsSystem(f.state, self.registry)
        access = NPCStorageAccess(f.state, None, p, None, goods)
        f.commerce = NPCCommerceSystem(f.state, self.registry, f.e, goods, p, access)
        f.state.discovered_settlements = ["V"]
        f.state.visited_settlements = ["V"]
        f.ctx = SimpleNamespace(sim=f.sim, player_id=1)
        f.nav = NavigationStack(RouteState("root","Market",selected=3,scroll=1))
        return f

    def totals(self, f):
        result = f.totals()
        result[roads.COPPER] += sum(sum(t.guild_funds.values()) for t in f.state.settlements.values())
        for c in f.state.containers.values():
            result.update(c.items)
        for n in f.state.npcs.values():
            result.update(n.inventory)
        for o in f.state.freight_orders.values():
            if o.status != "open":
                result[o.item_id] += o.quantity
        return result

    def verify(self,f):
        raw = f.state.to_dict()
        self.assertEqual(validate_sim_state(raw), [])
        self.assertEqual(LivingWorldState.from_dict(raw).to_dict(),raw)

    def shop(self):
        """The shop's wall is one step from the street. A partition separates counter and chest."""
        f = self.market()
        f.stall.enclosed, f.stall.building_form, f.stall.entrance = True, "workshop_block", (3,1)
        f.physical.shell_for_building = lambda site: SimpleNamespace(settlement_id="V",door_uids=("door","side"))
        f.physical.frontage_for = lambda site, uid="door": WorldPos(3 if uid=="door" else 9,0,0)
        f.door = DoorSecurityState("door", "V", "stall", 3, 1, access="public")
        f.state.door_security["door"] = f.door
        f.state.door_security["side"] = replace(f.door, uid="side", x=9)
        f.fixture = InteriorFurniture("chest","core:ironbound_coffer_piece",5200,800,800,600)
        f.plan = InteriorPlan("interior:stall","stall","door",3,1,0,7000,6000,function="market",
                              entry_x=1500, entry_y=4900, furniture=[f.fixture],
                              walls=[InteriorRect(3000,0,300,3400)])
        f.state.interiors[f.plan.uid] = f.plan
        f.actor = InteriorActor(f.plan.uid,1200,1200)
        f.state.interior_actors[f.merchant.uid] = f.actor
        f.bin.interior_space_id, f.bin.interior_furniture_uid = f.plan.uid, f.fixture.uid
        f.state.containers["indoor-storage:box"] = f.state.containers.pop("box")
        f.bin.profile_id = "core:household_chest"
        f.bin.items = {TOOL:3}
        f.gear = ArtifactSystem(f.state,self.registry,b"shop").create(
            TOOL,"maker",1,quality_hint=95,owner="container:box")
        f.sim.npcs = ai = NPCSystem(f.state,b"shop",f.e.history)
        ai.commerce, ai.storage_access = f.commerce, f.commerce.storage_access
        f.inside = f.sim.interiors = InteriorSystem(f.sim)
        ai.storage_access.interiors = ai.interiors = f.inside
        f.before = self.totals(f)
        return f

    def walk_to_bin(self, f, minute):
        for tick in range(minute, minute+24):
            if not f.merchant.tasks:
                break
            self.assertTrue(f.inside._storage_tick(f.merchant, f.actor, f.plan, tick))
        self.assertFalse(f.merchant.tasks)
        self.assertTrue(f.commerce.storage_access.in_reach(f.merchant, f.bin))

    def packed_shop(self, f=None):
        f = f or self.shop()
        consign.counter_shift(f.commerce,f.merchant,f.a,10)
        self.assertEqual(f.merchant.tasks[0]["action"],"commerce_consign")
        self.assertFalse(f.state.freight_orders)
        self.verify(f)
        self.walk_to_bin(f,11)
        f.note, = f.state.freight_orders.values()
        self.assertEqual((f.note.status,f.note.quantity,f.bin.items[TOOL]),("packed",2,1))
        self.assertEqual(f.gear.owner,f.note.uid)
        self.verify(f)
        return f

    def staged_shop(self, f=None):
        f = self.packed_shop(f)
        # Use the real departure route. Only the exterior collision service
        # is replaced, because the fixture has no generated terrain.
        with patch.object(f.inside,"_exterior_landing",return_value=WorldPos(3,0,0)):
            for tick in range(40,64):
                f.inside._workplace_tick(f.merchant,f.actor,f.plan,tick)
                if f.merchant.uid not in f.state.interior_actors:
                    break
                self.assertEqual(f.note.status,"packed")
        self.assertEqual((f.note.status,f.note.door_uid),("sealed","door"))
        self.verify(f)
        return f

    def test_enclosed_shop_carries_packet_out_before_midnight_dispatch(self):
        f = self.staged_shop()
        f.door.locked = True  # Porter takes the packet from outside.
        snapshot = f.state.to_dict()
        self.assertIn("1 outside", " ".join(guild_lines(f.state,f.a)))
        self.assertEqual(f.state.to_dict(),snapshot)
        f.e.start_caravans(1440)
        c, = f.traveling()
        self.assertEqual((f.note.status,f.note.train_uid,f.note.door_uid),("aboard",c.uid,""))
        self.assertEqual(reserved(f.state,c),2)
        self.assertNotIn(TOOL,c.goods)
        self.verify(f)
        f.b.prices[TOOL] = 12
        cash = f.merchant.wealth
        gross = f.e._import_price(f.b,TOOL)*2
        f.e.process_caravans(c.arrive_minute)
        self.assertEqual(f.merchant.wealth,cash+gross-gross//10)
        self.assertEqual(f.a.guild_funds["trade"],gross//10)
        self.assertEqual(f.gear.owner,f.b.uid)
        self.assertEqual(f.b.stocks[TOOL],2)
        self.assertFalse(f.state.freight_orders)
        self.assertEqual(f.before,self.totals(f))

    def test_never_collect_indoors_or_at_another_exit(self):
        for change in ("inside","blocked","other_door","private","destroyed","sold"):
            with self.subTest(change=change):
                f = self.packed_shop() if change=="inside" else self.staged_shop()
                if change=="blocked": f.road.blocked=True
                if change=="other_door": f.note.door_uid="side"
                if change=="private": f.door.access="private"
                if change=="destroyed": f.stall.destroyed=True
                if change=="sold": f.a.property_owners["stall"]="farmer"
                f.e.start_caravans(120)
                self.assertFalse(f.note.train_uid)
                self.assertEqual(f.gear.owner,f.note.uid)
                self.assertEqual(f.before,self.totals(f))

    def test_recheck_title_and_stock_after_walking(self):
        for change in ("sold","removed","one_left"):
            with self.subTest(change=change):
                f = self.shop()
                consign.counter_shift(f.commerce,f.merchant,f.a,10)
                if change=="sold": f.a.property_owners["stall"]="farmer"
                if change=="removed": f.bin.condition=0
                if change=="one_left": f.bin.items[TOOL]=1
                before = self.totals(f)
                self.walk_to_bin(f,11)
                self.assertFalse(f.state.freight_orders)
                self.assertEqual(before,self.totals(f))

    def test_refused_shop_packet_needs_owner_at_bin(self):
        f = self.staged_shop()
        f.e.start_caravans(120)
        f.b.wealth = 0
        before = self.totals(f)
        for _ in range(2):
            f.e.process_caravans(f.traveling()[0].arrive_minute)
        self.assertEqual(f.note.status,"ready")
        self.verify(f)
        f.actor = InteriorActor(f.plan.uid,1200,1200)
        f.inside._put_actor(f.merchant.uid,f.actor)
        consign.counter_shift(f.commerce,f.merchant,f.a,1800)
        self.assertEqual(f.bin.items[TOOL],1)
        self.assertEqual(f.merchant.tasks[0]["action"],"commerce_deposit_consignment")
        f.road.blocked = True
        self.walk_to_bin(f,1801)
        self.assertEqual(f.bin.items[TOOL],1)
        self.assertEqual(f.note.status,"ready")
        f.road.blocked = False
        consign.counter_shift(f.commerce,f.merchant,f.a,1830)
        self.assertEqual(f.gear.owner,"container:box")
        self.assertEqual(f.bin.items[TOOL],3)
        self.assertFalse(f.state.freight_orders)
        self.assertEqual(before,self.totals(f))

    @skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_private_shop_movement_and_sale_match_native(self):
        def run(f):
            self.staged_shop(f)
            f.e.start_caravans(1440)
            f.e.process_caravans(f.traveling()[0].arrive_minute)
            self.assertEqual(f.b.stocks[TOOL],2)
            self.assertEqual(self.totals(f),f.before)
            return f.state.to_dict()
        baseline = run(self.shop())
        f = self.shop()
        with terrain_worker(require_full=True) as client, interior_batches(f.sim,client,True) as paths, \
                movement_batches(f.sim,client,True) as moves, markets_batches(f.sim,client,True) as markets:
            self.assertEqual(run(f),baseline)
        for records in (paths, moves, markets):
            self.assertEqual((records["errors"],records["fallback"]), (0,0))
            self.assertGreater(records["verified"], 0)

    def test_legacy_notes_and_interrupted_indoor_work(self):
        f = self.packed_shop()
        snapshot = f.state.to_dict()
        order = snapshot["freight_orders"][f.note.uid]
        order["door_uid"] = "door"
        self.assertIn("invalid guild treasury or freight order",validate_sim_state(snapshot))
        order.pop("door_uid")
        order["status"] = "sealed"
        self.assertFalse(validate_sim_state(snapshot))
        self.assertEqual(LivingWorldState.from_dict(snapshot).freight_orders[f.note.uid].door_uid,"")
        f.inside._remove_actor(f.merchant.uid)
        orders.upkeep(f.e,f.note.created+LIFETIME)
        self.assertEqual(f.note.status,"ready")
        orders.upkeep(f.e,f.note.received+LIFETIME)
        self.assertFalse(f.state.freight_orders)
        self.assertEqual(f.gear.owner,f.a.uid)
        self.assertEqual(f.before,self.totals(f))

    def test_farmer_restock_and_public_purchase_are_paid_once(self):
        f = self.market()
        before = self.totals(f)
        self.assertTrue(orders.request_seed(f.e,f.farmer,f.a,SEED,12,110))
        self.assertFalse(orders.request_seed(f.e,f.farmer,f.a,SEED,12,111))
        self.assertFalse(orders.request_seed(f.e,f.farmer,f.a,TOOL,12,111))
        purse = dict(f.a.guild_funds)
        self.assertEqual(self.totals(f),before)
        f.e.start_caravans(120)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        train, = f.traveling()
        self.assertEqual(reserved(f.state,train),12)
        self.assertEqual(f.b.stocks[SEED],108)
        self.assertEqual(f.a.stocks.get(SEED,0),0)
        self.assertEqual(f.a.guild_funds["commons"],purse["commons"]-12)
        self.assertEqual(f.a.guild_funds["trade"],purse["trade"])
        self.assertEqual(self.totals(f),before)
        self.verify(f)
        f.e.process_caravans(train.arrive_minute)
        self.assertFalse(f.state.freight_orders)
        self.assertEqual(f.a.stocks[SEED],12)
        task = dict(action="commerce_buy", items={SEED:3})
        self.assertTrue(f.commerce.execute(f.farmer,f.a,task,train.arrive_minute+1))
        self.assertLess(f.farmer.wealth,100)
        self.assertEqual(f.farmer.inventory[SEED],3)
        self.assertEqual(f.a.stocks[SEED],9)
        self.assertEqual(before,self.totals(f))

    def test_neighbor_can_supply_a_noncapital_and_respects_blocked_route(self):
        f = self.market()
        f.b.is_capital = False
        f.b.council = {}
        f.b.labor_pool["merchant"] = 2
        before = self.totals(f)
        orders.request_seed(f.e,f.farmer,f.a,SEED,24,120)
        f.state.route_infrastructure["line"].blocked = True
        orders.regional_pickups(f.e,set(),150)
        self.assertFalse(f.traveling())
        f.state.route_infrastructure["line"].blocked = False
        orders.regional_pickups(f.e,set(),200)
        c, = f.traveling()
        self.assertEqual((reserved(f.state,c), c.route_id), (24,"line:b"))
        self.verify(f)
        f.e.process_caravans(c.arrive_minute)
        self.assertEqual(f.a.stocks[SEED],24)
        self.assertEqual(before,self.totals(f))
        self.assertEqual(f.state.trade_routes["line:b"].traffic,1)

    def test_seed_priority_beats_speculative_goods_and_borrows_no_other_purse(self):
        f = self.market()
        f.a.stocks[SEED] = 70
        f.b.stocks = {}
        f.farmer.settlement_id = f.b.uid
        f.state.npcs["tr"].wealth = 66
        self.assertTrue(orders.request_seed(f.e,f.farmer,f.b,SEED,24,110))
        f.b.guild_funds["commons"] = 19
        other = f.b.guild_funds["trade"]
        before = self.totals(f)
        f.e.start_caravans(120)
        train, = f.traveling()
        self.assertEqual((train.capacity,reserved(f.state,train)), (28,19))
        self.assertEqual(f.b.guild_funds["trade"],other)
        self.assertEqual(f.b.guild_funds["commons"],0)
        self.assertEqual(f.a.stocks[SEED],51)
        self.assertEqual(sum(train.goods.values()),9)
        f.e.process_caravans(train.arrive_minute)
        self.assertEqual(f.b.stocks[SEED],19)
        self.assertEqual(before,self.totals(f))

    def test_unclaimed_order_releases_only_once_and_funding_is_weekly(self):
        f = self.market()
        before = self.totals(f)
        note = orders.post(f.e,f.a,"player",SEED,6,100,"trade")
        grant = dict(f.a.guild_funds)
        orders.upkeep(f.e,5*1440)
        self.assertEqual(f.a.guild_funds,grant)
        f.e.start_caravans(5*1440+120)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        self.assertEqual(note.status,"ready")
        self.assertNotIn(SEED,f.a.stocks)
        self.verify(f)
        for _ in range(2):
            orders.upkeep(f.e,note.received+LIFETIME)
        self.assertEqual(f.a.stocks[SEED],6)
        self.assertFalse(f.state.freight_orders)
        self.assertEqual(before,self.totals(f))

    def test_capital_stall_sells_to_visiting_train_with_actual_proceeds(self):
        f = self.market()
        local = f.merchant
        local.settlement_id = f.b.uid
        f.a.property_owners.clear()
        f.b.property_owners["stall"] = local.uid
        f.bin.settlement_id = f.b.uid
        f.bin.items = {TOOL:3}
        f.physical.active_settlement_ids = ("C",)
        f.physical.market_points = {"C":WorldPos(0,0,0)}
        f.physical.caravan_roads = {"line":roads.RoadTrace("1,0",((1,0),(0,0)))}
        # This train's home invests its own treasury in the absence of a sponsor.
        f.a.wealth = 8000
        order = consign.seal(f.commerce,local,f.b,110)
        before = self.totals(f)
        f.e.start_caravans(120)
        train, = f.traveling()
        price = f.e._import_price(f.b,TOOL)
        f.e.process_caravans(train.arrive_minute)
        back, = f.traveling()
        self.assertEqual(back.goods[TOOL],2)
        self.assertNotIn(order.uid,f.state.freight_orders)
        self.assertEqual(local.wealth,320+price*2-(price*2)//10)
        self.assertEqual(before,self.totals(f))
        f.e.process_caravans(back.arrive_minute)
        self.assertEqual(f.a.stocks[TOOL],2)
        self.assertEqual(before,self.totals(f))

    def test_player_orders_with_leader_collects_at_market_after_confirming(self):
        f = self.market()
        before = self.totals(f)
        f.e.start_caravans(120)
        train, = f.traveling()
        f.sim.player_pos = WorldPos(0,0,0)
        catalog = desk.catalogue(f.sim,f.a,train.uid)
        requested = "core:barley_seed"
        f.b.stocks[requested] = 30
        before[requested] = 30
        parent, snapshot = f.nav.snapshot(), f.state.to_dict()
        keys = ["UI_SELECT:7","\r"] + ["DOWN"]*catalog.index(requested) + ["\r","\r","\r"]
        command = exchange(f.ctx,_fake_term(keys),train.uid,f.nav)
        self.assertEqual(f.state.to_dict(),snapshot)
        self.assertEqual(f.nav.snapshot(),parent)
        self.assertEqual(command.item_id,requested)
        self.assertIn("lodged",desk.execute(f.sim,command))
        self.assertIn("already",desk.execute(f.sim,command))
        self.assertEqual(f.inv.count(roads.COPPER),500)
        f.e.process_caravans(train.arrive_minute)
        back, = f.traveling()
        self.verify(f)
        f.sim.clock.minute = back.arrive_minute
        f.e.process_caravans(f.sim.clock.minute)
        self.assertIn("1 ready", " ".join(town_accounts(f.state,f.a)))
        command = choose(f.ctx,_fake_term(["DOWN","\r","\r"]),f.nav,town=f.a)
        self.assertEqual(command.action,"collect")
        f.sim.player_pos = WorldPos(20,0,0)
        self.assertIn("Move back",desk.execute(f.sim,command))
        f.sim.player_pos = WorldPos(0,0,0)
        self.assertIn("unavailable",desk.execute(f.sim,replace(command,price=0)))
        self.assertIn("Collected",desk.execute(f.sim,command))
        self.assertIn("changed",desk.execute(f.sim,command))
        self.assertEqual(before,self.totals(f))

    def test_escape_and_failed_orders_do_not_mutate_or_leak_supply(self):
        f = self.market()
        before, parent = f.state.to_dict(), f.nav.snapshot()
        term = _fake_term(["\r","\r","\r","ESC","ESC","ESC","ESC"])
        self.assertIsNone(choose(f.ctx,term,f.nav,town=f.a))
        self.assertEqual(f.state.to_dict(),before)
        self.assertEqual(f.nav.snapshot(),parent)
        cmd = FreightOrderCommand(1,"V","post",SEED,3,desk.charge(orders.ceiling(self.registry,SEED)))
        self.assertIn("changed",desk.execute(f.sim, replace(cmd,price=0)))
        self.assertIn("lodged",desk.execute(f.sim,cmd))
        note, = f.state.freight_orders.values()
        self.assertIn("cancelled",desk.execute(f.sim,replace(cmd,action="cancel",note_uid=note.uid)))
        self.assertFalse(f.state.freight_orders)

    def test_graphical_review_accepts_a_click_and_only_returns_a_command(self):
        f = self.market()
        before = f.state.to_dict()
        term = _fake_term(["UI_SELECT:0", "UI_SELECT:1", "UI_SELECT:1", "UI_SELECT:0"])
        term.present_menu = lambda *args, **kwargs: None
        cmd = choose(f.ctx,term,f.nav,town=f.a)
        self.assertEqual((cmd.action,cmd.quantity),("post",3))
        self.assertEqual(before,f.state.to_dict())

    def packet(self):
        f = self.market()
        f.bin.items = {TOOL:3}
        f.gear = ArtifactSystem(f.state, self.registry, b"smith").create(
            TOOL, "maker", 1, quality_hint=95, owner="container:box")
        f.before = self.totals(f)
        f.note = consign.seal(f.commerce,f.merchant,f.a,112)
        self.assertEqual(f.gear.owner,f.note.uid)
        self.assertIsNone(consign.seal(f.commerce,f.merchant,f.a,113))
        self.assertEqual(f.bin.items,{TOOL:1})
        self.assertEqual(self.totals(f),f.before)
        return f

    def test_authorized_private_departure_commission_and_identity(self):
        f = self.packet()
        f.e.start_caravans(120)
        c, = f.traveling()
        self.assertEqual(f.note.train_uid,c.uid)
        self.assertNotIn(TOOL,c.goods)
        self.assertLessEqual(sum(c.goods.values())+reserved(f.state,c),c.capacity)
        self.verify(f)
        f.b.prices[TOOL] = 12
        cash = f.merchant.wealth
        gross = f.e._import_price(f.b,TOOL)*2
        f.e.process_caravans(c.arrive_minute)
        self.assertEqual(f.merchant.wealth,cash+gross-gross//10)
        self.assertEqual(f.a.guild_funds["trade"],gross//10)
        self.assertEqual(f.gear.owner,"C")
        self.assertEqual(f.b.stocks[TOOL],2)
        self.assertFalse(f.state.freight_orders)
        self.assertEqual(f.before,self.totals(f))

    def test_blocked_and_insolvent_consignment_returns_at_attended_bin(self):
        f = self.packet()
        f.road.blocked = True
        f.e.start_caravans(120)
        self.assertEqual(f.note.status,"sealed")
        orders.upkeep(f.e,112+LIFETIME)
        self.assertEqual(f.gear.owner,"container:box")
        self.assertEqual(f.bin.items,{TOOL:3})
        f = self.packet()
        f.e.start_caravans(120)
        f.b.wealth = 0
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        self.assertEqual(f.note.status,"aboard")
        f.merchant.x = 55
        f.e.process_caravans(f.traveling()[0].arrive_minute)
        self.assertEqual(f.note.status,"ready")
        self.assertEqual(f.bin.items,{TOOL:1})
        f.merchant.x = 3
        consign.counter_shift(f.commerce,f.merchant,f.a,1800)
        self.assertEqual(f.bin.items,{TOOL:3})
        self.assertFalse(f.state.freight_orders)

    def test_bad_save_oversubscription_legacy_and_loss(self):
        f = self.packet()
        f.e.start_caravans(120)
        train, = f.traveling()
        raw = f.state.to_dict()
        for key,value in (("quantity",24),("train_uid","void"),("item_id",""),("paid",100)):
            broken = deepcopy(raw)
            broken["freight_orders"][f.note.uid][key] = value
            self.assertIn("invalid guild treasury or freight order", validate_sim_state(broken))
        broken = deepcopy(raw)
        broken["settlements"]["V"]["guild_funds"] = {"trade":-1}
        self.assertIn("invalid guild treasury or freight order",validate_sim_state(broken))
        del raw["freight_orders"]
        del raw["settlements"]["V"]["guild_funds"]
        legacy = LivingWorldState.from_dict(raw)
        self.assertFalse(legacy.freight_orders)
        self.assertFalse(legacy.settlements["V"].guild_funds)
        del f.state.trade_routes[train.route_id]
        f.e.process_caravans(train.arrive_minute)
        self.assertEqual(train.status,"lost")
        self.assertEqual(train.goods[TOOL],2)
        self.assertEqual(f.gear.owner,train.uid)
        self.assertFalse(f.state.freight_orders)

    @skipUnless(sys.platform == "win32" and LIBRARY.is_file(), "optional Blood worker")
    def test_native_sourcing_integrated_state_and_valid_ranges(self):
        f, reference = self.market(), self.market()
        rows = [(i%200,i%23,i%25,1+i%101,1+i%203,i%400,i%73,i%5,i%40) for i in range(1500)]
        def run(g):
            orders.request_seed(g.e,g.farmer,g.a,SEED,15,100)
            g.e.start_caravans(120)
            for _ in range(2):
                g.e.process_caravans(g.traveling()[0].arrive_minute)
        run(reference)
        with terrain_worker(require_full=True) as client, markets_batches(f.sim,client,True) as stats:
            self.assertEqual(f.e.regional_calculation(SOURCING,rows),calculate(SOURCING,rows))
            run(f)
        self.assertEqual(reference.state.to_dict(),f.state.to_dict())
        self.assertGreater(stats["sourcing"],1500)
        self.assertEqual((stats["errors"],stats["fallback"]), (0,0))
