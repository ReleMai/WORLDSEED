"""Chartered wagons must use one inventory, local road and paying employer."""
from collections import Counter
from types import SimpleNamespace as Box
import unittest

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.caravan_routes import RoadTrace, bind_roads
from worldseed.systems.caravan_trade import (caravan_at, trade_caravan, trade_quote,
                                            trade_quotes, visible_caravans)
from worldseed.systems.economy import EconomySystem
from worldseed.systems.history import HistorySystem
from worldseed.systems.state import (FactionState, LivingWorldState, NPCState, RouteInfrastructureState,
                                    SettlementState, TradeRouteState, pos_key)

ORE, PICK, BREAD, COPPER = 'core:iron_ore', 'core:iron_pick', 'core:bread', 'core:copper_coin'


class FreightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = s = LivingWorldState(clock_minute=120)
        self.e = EconomySystem(s,self.registry,b'freight',HistorySystem(s))
        self.a = a = SettlementState('V','Ford',0,0,10,10,60,'','','F',
            wealth=600,stocks={ORE:150},founding_population=60,founding_prosperity=45,
            resource_specializations=['mining'],labor_pool={'general':8,'guard':4,'merchant':2})
        self.b = b = SettlementState('C','Seat',1,0,524,10,380,'','','F',
            wealth=12000,stocks={PICK:72,BREAD:300},is_capital=True,
            founding_population=380,founding_prosperity=90)
        s.settlements = {'V':a,'C':b}
        s.factions['F'] = FactionState('F','Seat','')
        s.npcs['tr'] = NPCState('tr','Mara',39,'merchant',[],10,10,0,'V','F',wealth=320)
        self.link('line',a,b)
        self.inv = Inventory({COPPER:500})
        self.terrain = Box(tags=(),passable=True)
        self.sim = Box(player_pos=WorldPos(0,0,0),state=s,economy=self.e,clock=Box(minute=120),
            registry=self.registry,entities=Box(get=lambda *_:self.inv),player_id=1,
            settlement_physicalization=Box(
                caravan_roads={'line':RoadTrace('0,0',tuple((x,0) for x in range(60)))},
                shell_at=lambda p:None,cell_at=lambda p:None,crossing_at=lambda p:None,
                passable=lambda p:True),
            world=Box(prepared_tile_at=lambda p:Box(terrain=self.terrain)),
            building=Box(roof_at=lambda p:None),visible_tiles_set={pos_key(i,0,0) for i in range(60)})

    def link(self,uid,a,b):
        for suffix,x,y in ((':a',a,b),(':b',b,a)):
            route = TradeRouteState(uid+suffix,x.uid,y.uid,1,0,60,
                waypoints=[f'{x.region_x},0',f'{y.region_x},0'],travel_minutes=360,physical_route_id=uid)
            self.state.trade_routes[route.uid] = route
        self.state.route_infrastructure[uid] = RouteInfrastructureState(uid)

    def traveling(self):
        return [c for c in self.state.caravans.values() if c.status=='traveling']

    def totals(self):
        total = Counter(self.inv.items)
        for t in self.state.settlements.values():
            total.update(t.stocks)
            total[COPPER] += t.wealth
        for c in self.state.caravans.values():
            total.update(c.goods)
            total[COPPER] += c.wealth
        total[COPPER] += self.state.factions['F'].treasury+sum(n.wealth for n in self.state.npcs.values())
        return total

    def test_two_way_settlement_conserves_goods_crew_and_copper(self):
        total = self.totals()
        hands = sum(self.a.labor_pool.values())
        self.e.start_caravans(120)
        c, = self.traveling()
        self.assertEqual((c.guards,c.wagons,c.porters),(4,2,2))
        self.assertEqual(self.a.labor_pool['caravan'],7)
        self.assertEqual(sum(self.a.labor_pool.values()),hands)
        self.assertEqual(self.state.npcs['tr'].wealth,320-c.advance-c.hire_cost)
        self.e._create_caravans(121)
        self.assertEqual(self.traveling(),[c])
        self.assertEqual(total,self.totals())
        sent = c.goods[ORE]
        self.e.process_caravans(c.arrive_minute)
        r, = self.traveling()
        self.assertEqual(self.b.stocks[ORE],sent)
        self.assertEqual(c.goods,{})
        self.assertTrue(r.returning)
        self.assertGreater(r.goods[PICK],0)
        self.assertGreater(r.goods[BREAD],0)
        self.assertGreater(r.wealth,r.advance)
        self.assertEqual(total,self.totals())
        self.e.process_caravans(r.arrive_minute)
        self.e.process_caravans(r.arrive_minute)
        self.assertFalse(self.traveling())
        self.assertGreater(self.a.stocks[PICK],0)
        self.assertGreater(self.a.wealth,600)
        self.assertEqual(total,self.totals())
        self.e.freight.dispatch(1500)
        self.assertFalse(self.traveling())
        self.e._build_labor_pool(self.a)
        self.e.freight.dispatch(1560)
        self.assertEqual(len(self.traveling()),1)
        self.assertEqual(total,self.totals())

    def test_hamlet_budget_and_rejected_shipment(self):
        self.state.npcs.clear()
        self.a.wealth = 340
        self.a.labor_pool = {'general':3}
        self.e.start_caravans(120)
        c, = self.traveling()
        self.assertEqual((c.guards,c.capacity,c.wagons),(1,12,1))
        self.b.wealth = 0
        total = self.totals()
        self.e.process_caravans(c.arrive_minute)
        r, = self.traveling()
        self.assertIn(ORE,r.goods)
        self.e.process_caravans(r.arrive_minute)
        self.assertEqual(self.a.stocks[ORE],150)
        self.assertEqual(total,self.totals())
        self.e._build_labor_pool(self.a)
        self.b.wealth = 1000
        self.e.freight.dispatch(3*1440+120)
        self.assertFalse(self.traveling())

    def test_multi_leg_purchase_only_at_capital(self):
        s = self.state
        s.trade_routes.clear()
        mid = SettlementState('M','Stop',2,0,1030,0,25,'','','F',founding_population=25)
        s.settlements[mid.uid] = mid
        self.link('first',self.a,mid)
        self.link('second',mid,self.b)
        total = self.totals()
        self.e.start_caravans(120)
        for dest in ('M','C','M','V'):
            c, = self.traveling()
            self.assertEqual(c.destination,dest)
            self.e.process_caravans(c.arrive_minute)
            self.assertEqual(total,self.totals())
        self.assertFalse(self.traveling())
        self.assertNotIn(ORE,mid.stocks)
        self.assertGreater(self.a.stocks[PICK],0)

    def test_observe_move_close_trade_and_revalidate(self):
        total = self.totals()
        self.e.start_caravans(120)
        c, = self.traveling()
        sim = self.sim
        before = sim.state.to_dict()
        v = caravan_at(sim,sim.player_pos)
        self.assertTrue(v.near)
        self.assertEqual(v.destination,'Unknown settlement')
        self.assertEqual(len(v.trail),3*c.wagons+c.guards+c.porters)
        price = trade_quotes(sim,c.uid,[ORE,BREAD],True)[ORE]
        self.assertEqual(before,sim.state.to_dict())
        self.assertIn('Purchased',trade_caravan(sim,c.uid,ORE,1,True,price))
        self.assertEqual(self.inv.count(ORE),1)
        self.assertEqual(total,self.totals())
        sale = trade_quote(sim,c.uid,ORE,False)
        self.assertIn('Sold',trade_caravan(sim,c.uid,ORE,1,False,sale))
        self.assertEqual(total,self.totals())
        self.terrain.tags = ('water',)
        self.assertFalse(visible_caravans(sim))
        self.terrain.tags = ()
        sim.visible_tiles_set.remove(pos_key(v.x,v.y,0))
        self.assertFalse(visible_caravans(sim))
        sim.visible_tiles_set.add(pos_key(v.x,v.y,0))
        sim.state.route_infrastructure['line'].blocked = True
        old = c.arrive_minute
        self.e.process_caravans(320)
        self.assertEqual(c.arrive_minute,old+200)
        sim.clock.minute = 320
        self.assertTrue(caravan_at(sim,sim.player_pos).blocked)
        sim.state.route_infrastructure['line'].blocked = False
        sim.clock.minute = 495
        self.assertGreater(visible_caravans(sim)[0].x,v.x)
        before = sim.state.to_dict()
        self.assertIn('moved',trade_caravan(sim,c.uid,ORE,1,True,price))
        self.assertEqual(before,sim.state.to_dict())
        self.assertEqual(total,self.totals())

    def test_roundtrip_pending_contract_verifier_and_legacy(self):
        self.e.start_caravans(120)
        c, = self.traveling()
        raw = self.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).caravans[c.uid],c)
        self.assertFalse([x for x in validate_sim_state(raw) if 'caravan' in x])
        row = raw['caravans'][c.uid]
        row['halt_until'] = row['arrive_minute']+1
        self.assertTrue(any('caravan timing' in x for x in validate_sim_state(raw)))
        del row['halt_until']
        self.assertEqual(LivingWorldState.from_dict(raw).caravans[c.uid].halt_until,0)
        row['capacity'] = 1
        self.assertTrue(any('caravan capacity' in x for x in validate_sim_state(raw)))
        for key in ('leader','sponsor_uid','home_uid','market_uid','legs','leg_index','wagons',
                    'porters','capacity','advance','hire_cost','held_minutes','checked_minute'):
            del row[key]
        self.assertFalse(LivingWorldState.from_dict(raw).caravans[c.uid].leader)
        self.assertFalse([x for x in validate_sim_state(raw) if 'caravan' in x])

    def test_bound_gateway_reaches_market_in_both_directions(self):
        market = WorldPos(1,0,0)
        street = Box(route_id='line',blocked=False,polyline=[(x,0) for x in range(2,23)])
        skeleton = Box(roads=[street],plan=Box(gateway_cells=[]))
        regional = Box(route_id='line',polyline=[(x,0) for x in range(22,60)])
        physical = self.sim.settlement_physicalization
        physical.market_points = {'V':market}
        physical.skeleton_for = lambda _:skeleton
        physical.route_segments = lambda:[regional]
        physical.caravan_roads = bind_roads(physical)
        self.assertEqual(physical.caravan_roads['line'].cells,tuple((x,0) for x in range(2,60)))
        self.e.start_caravans(120)
        c, = self.traveling()
        self.assertEqual(visible_caravans(self.sim)[0].trail[-1],(2,0))
        self.e.process_caravans(c.arrive_minute)
        r, = self.traveling()
        self.sim.clock.minute = r.arrive_minute-30
        v, = visible_caravans(self.sim)
        self.assertEqual((v.x,v.dx),(2,-1))
        self.terrain.tags = ('water',)
        crossing = Box(kind='bridge',condition=100,blocked=False)
        physical.crossing_at = lambda _:crossing
        self.assertEqual(visible_caravans(self.sim),(v,))
        crossing.blocked = True
        self.assertFalse(visible_caravans(self.sim))

    def test_ferry_keeps_train_in_view_only_on_the_booked_span(self):
        self.e.start_caravans(120)
        self.sim.clock.minute = 249
        dry, = visible_caravans(self.sim)
        self.assertGreater(dry.travel_seconds,1.)
        self.terrain.tags = ("water",)
        span = Box(kind="ferry",condition=100,blocked=False,cells=[(dry.x,dry.y),*dry.trail])
        self.sim.settlement_physicalization.crossing_at = lambda _:span
        deck, = visible_caravans(self.sim)
        self.assertEqual(deck.trail,dry.trail)
        self.assertEqual(deck.ferry,frozenset(span.cells))
        span.blocked = True
        self.assertFalse(visible_caravans(self.sim))
        span.blocked = False
        span.cells.pop(0)
        self.assertFalse(visible_caravans(self.sim))

    def test_rejects_missing_market_and_insufficient_hands(self):
        self.a.labor_pool = {'general':1,'guard':4}
        self.e.start_caravans(120)
        self.assertFalse(self.traveling())
        self.a.labor_pool['general'] = 8
        self.e.start_caravans(120)
        c, = self.traveling()
        unit = trade_quote(self.sim,c.uid,ORE,True)
        del self.state.settlements[c.home_uid]
        total = self.totals()
        self.assertIn('moved',trade_caravan(self.sim,c.uid,ORE,1,True,unit))
        self.assertEqual(total,self.totals())
