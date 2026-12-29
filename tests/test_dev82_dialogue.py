"""Live guild interaction. No hearsay from hovering or simply opening a menu."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Box
import unittest
from unittest.mock import Mock

from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.sim.commands import AskCaravanCommand, CaravanTradeCommand
from worldseed.systems.caravan_routes import RoadTrace
from worldseed.systems.caravan_trade import caravan_at
from worldseed.systems.place_knowledge import reported_point, valid_places
from worldseed.systems.state import (CaravanState, LivingWorldState, NPCState, SettlementState,
                                     TradeRouteState, pos_key)
from worldseed.ui.caravan_exchange import COIN, exchange
from worldseed.ui.scene_targets import caravan_hit, sprite_target_at
from worldseed.ui.session import NavigationStack, RouteState


class DialogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        scene = build_fixture('camp',self.registry,Path(folder),width=640,height=480,zoom=28)
        self.addCleanup(scene.close)
        self.sim = sim = scene.sim
        self.ctx = Box(sim=sim,entities=sim.entities,player_id=sim.player_id,registry=sim.registry)
        self.inv = sim.entities.get(sim.player_id,Inventory)
        self.inv.items = {COIN:100}
        self.nav = NavigationStack(RouteState('actions','Actions',selected=5,scroll=3))
        p = sim.player_pos
        self.s = s = sim.state
        s.settlements['farm'] = SettlementState('farm','Oakmead',0,0,132,20,60,'','','')
        s.settlements['port'] = SettlementState('port','Westpier',1,0,540,50,330,'','','',
                                                prices={'core:wood':4},resource_specializations=['mining'])
        s.npcs['owner'] = NPCState('owner','Mira Swift',39,'merchant',[],132,20,0,'farm','',wealth=764)
        road = TradeRouteState('road:a','farm','port',1,10,35,waypoints=['0,0'],physical_route_id='road',
                               toll_copper=12)
        s.trade_routes[road.uid] = road
        self.c = c = CaravanState('caravan:61','farm','port',{'core:wood':9},60,sim.clock.minute,
            sim.clock.minute+500,route_id=road.uid,leader='Bryn Vale',sponsor_uid='owner',advance=66,
            home_uid='farm',market_uid='port',wagons=1,porters=1,guards=2,capacity=18)
        s.caravans[c.uid] = c
        cells = tuple((x,p.y) for x in range(p.x-3,p.x+13))
        sim.visible_tiles_set.update(pos_key(x,y,0) for x,y in cells)
        sim.settlement_physicalization.caravan_roads = {'road':RoadTrace('0,0',cells)}
        sim.economy.freight.reindex()
        self.assertTrue(caravan_at(sim,p).near)

    def ask(self, topic):
        self.sim.execute(AskCaravanCommand(self.ctx.player_id,self.c.uid,topic))
        return self.sim.log[-1].message

    def test_hailing_a_moving_train_stops_it_without_rewinding_or_double_charging(self):
        from worldseed.systems.caravan_routes import travel_elapsed
        c,sim = self.c,self.sim
        now = sim.clock.minute
        c.depart_minute -= 120
        c.arrive_minute -= 120
        c.checked_minute = now
        before = caravan_at(sim,sim.player_pos)
        self.assertFalse(before.stopped)
        self.assertEqual(c.held_minutes,0)
        app._caravan_click(self.ctx,_fake_term(["ESC"]),sim.player_pos,c.uid)
        self.ask("news")
        stopped = caravan_at(sim,sim.player_pos)
        self.assertTrue(stopped.stopped)
        self.assertEqual((before.x,before.y),(stopped.x,stopped.y))
        self.assertEqual((c.halt_until,c.held_minutes,c.arrive_minute),(now+10,10,now+390))
        self.assertEqual(travel_elapsed(c,now+8),120)
        self.assertEqual(travel_elapsed(c,now+11),121)
        raw = self.s.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).caravans[c.uid].halt_until,now+10)
        del raw["caravans"][c.uid]["halt_until"]
        self.assertEqual(LivingWorldState.from_dict(raw).caravans[c.uid].halt_until,0)
        self.s.trade_routes[c.route_id].capacity = 0
        sim.economy.freight.hold_closed_roads(now+20)
        self.assertEqual(c.held_minutes,20)

    def test_look_at_cargo_and_road_preserves_hidden_names_and_state(self):
        before = self.s.to_dict()
        parent = self.nav.snapshot()
        term = _fake_term(['UI_SELECT:3','ESC','UI_SELECT:5','ESC','ESC'])
        self.assertIsNone(exchange(self.ctx,term,self.c.uid,self.nav))
        text = ' '.join(term.frames)
        for word in ('Bryn Vale','9 × Wood','60 copper','toll is 12'):
            self.assertIn(word,text)
        for word in ('Mira Swift','Oakmead','Westpier','764','mining'):
            self.assertNotIn(word,text)
        self.assertEqual(self.s.to_dict(),before)
        self.assertEqual(parent,self.nav.snapshot())

    def test_deliberate_directions_teaches_testimony_but_no_visits_or_terrain(self):
        known = set(self.sim.discovered_tiles_set)
        visited = list(self.s.visited_settlements)
        term = _fake_term(['UI_SELECT:2','ESC','ESC'])
        self.assertIsNone(exchange(self.ctx,term,self.c.uid,self.nav))
        self.assertIn('Westpier',' '.join(term.frames))
        self.assertIn('road:a',self.s.discovered_routes)
        self.assertTrue({'farm','port'}.issubset(self.s.discovered_settlements))
        self.assertEqual(self.s.visited_settlements,visited)
        self.assertEqual(set(self.sim.discovered_tiles_set),known)
        for town in ('farm','port'):
            row = self.s.place_reports[town]
            self.assertEqual((row['source'],row['kind']),('Bryn Vale','directions'))
            self.assertEqual((row['x'],row['y']),reported_point(self.s.settlements[town],'directions'))
        self.assertIn('mining',self.ask('news'))
        raw = self.s.to_dict()
        self.assertTrue(valid_places(raw))
        self.assertEqual(LivingWorldState.from_dict(raw).place_reports,self.s.place_reports)

    def test_charter_uses_real_sponsor_without_granting_an_introduction(self):
        reply = self.ask('patron')
        self.assertIn('Mira Swift',reply)
        self.assertIn('66 copper',reply)
        self.assertNotIn('764',reply)
        self.assertIn('owner',self.s.discovered_npcs)
        self.assertNotIn('owner',self.s.introduced_npcs)
        self.assertNotIn('farm',self.s.discovered_settlements)
        self.c.sponsor_uid = ''
        self.assertIn('treasury back home',self.ask('patron'))
        self.ask('directions')
        self.assertIn('Oakmead',self.ask('patron'))

    def test_wrong_actor_hidden_or_replaced_train_teaches_nothing(self):
        before = self.s.to_dict()
        self.sim.execute(AskCaravanCommand(self.ctx.player_id+1,self.c.uid,'directions'))
        term = _fake_term([])
        self.assertIn('moved',app._caravan_click(self.ctx,term,self.sim.player_pos,'caravan:999'))
        self.sim.visible_tiles_set.clear()
        self.assertIn('out of reach',self.ask('directions'))
        self.assertIn('out of reach',self.ask('patron'))
        self.assertEqual(before,self.s.to_dict())

    def test_topmost_solid_pixel_targets_the_exact_wagon(self):
        def draw(uid,alpha):
            return Box(visual_id=uid,bounds=(0,0,10,10),clip_rects=[(0,0,10,10)],
                       image_w=1,image_h=1,rgba=bytes([1,1,1,alpha]))
        wagon = draw('actor:caravan:61:wagon:0',255)
        foreground = draw('actor:other',0)
        hits = [((4,2,0),foreground),((3,2,0),wagon)]
        context = dict(used=Mock(collidepoint=lambda pixel:True),sprite_targets=hits)
        self.assertEqual(caravan_hit(context,(5,3)),'UI_CARAVAN:3:2:caravan:61')
        self.assertEqual(sprite_target_at(hits,(5,3)),(3,2,0))
        foreground.rgba = bytes([2,2,2,255])
        self.assertIsNone(caravan_hit(context,(5,3)))
        self.assertIsNone(caravan_hit(context,(12,3)))

    def test_buy_three_sell_two_and_review_each_receipt_without_reopening(self):
        stages = []
        def show(presentation,title,rows,selected,**kwargs):
            data = kwargs['data']
            stages.append((data['step'],data['receipt'],data['buy']))
        term = _fake_term(['UI_SELECT:0','UI_SELECT:0','UI_SELECT:2','UI_SELECT:0',
                           'UI_SELECT:0','UI_ACTION:sell','UI_SELECT:0','UI_SELECT:1','UI_SELECT:0','ESC'])
        term.present_feature_menu = show
        result = app._caravan_click(self.ctx,term,self.sim.player_pos,self.c.uid)
        self.assertIn('Sold 2',result)
        self.assertEqual(stages[0][0],'caravan')
        self.assertIn('Purchased 3',stages[4][1])
        self.assertEqual(stages[6][2],False)
        self.assertEqual((self.inv.count(COIN),self.c.wealth),(91,69))
        self.assertEqual((self.inv.count('core:wood'),self.c.goods['core:wood']),(1,8))
        self.assertFalse(term.keys)

    def test_narrow_topic_answer_and_exact_quantity_restore_parent(self):
        before = self.nav.snapshot()
        term = _fake_term(['DOWN','DOWN','\r','ESC','ESC'],size=(38,14))
        self.assertIsNone(exchange(self.ctx,term,self.c.uid,self.nav))
        self.assertIn('Westpier',' '.join(term.frames))
        for page in term.frames:
            self.assertLessEqual(len(page.splitlines()),14)
            self.assertLessEqual(max(map(len,page.splitlines())),38)
        self.assertEqual(self.nav.snapshot(),before)
        order = exchange(self.ctx,_fake_term(['\r','\r','DOWN','DOWN','\r','\r']),self.c.uid,self.nav)
        self.assertEqual(order,CaravanTradeCommand(self.sim.player_id,self.c.uid,'core:wood',3,True,5))
        self.assertEqual(self.inv.count(COIN),100)
