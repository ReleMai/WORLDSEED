"""Road traffic, its material projection and the public trade actions."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

try:
    import pygame as pg
except ImportError:
    pg = None

from tests.test_ui_rc2 import _fake_term
from tools.reference_scene_fixtures import build_fixture
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.caravan_art import caravan_surface, member, party, visible_party
from worldseed.presentation.live_gpu_scene import capture_live_scene
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.sim.commands import CaravanTradeCommand
from worldseed.systems.caravan_routes import RoadTrace
from worldseed.systems.caravan_trade import caravan_at, visible_caravans
from worldseed.systems.state import CaravanState, SettlementState, TradeRouteState, pos_key
from worldseed.ui.caravan_exchange import COIN, exchange
from worldseed.ui.session import NavigationStack, RouteState


class RoadsideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        fixture = build_fixture('camp', self.registry, Path(directory), width=640, height=480, zoom=28)
        self.addCleanup(fixture.close)
        sim = self.sim = fixture.sim
        self.ctx = SimpleNamespace(sim=sim, entities=sim.entities, player_id=sim.player_id, registry=sim.registry)
        self.inv = sim.entities.get(sim.player_id, Inventory)
        self.inv.add(COIN, 80)
        p = sim.player_pos
        cells = tuple((x, p.y) for x in range(p.x-3, p.x+9))
        sim.visible_tiles_set.update(pos_key(x, y, 0) for x, y in cells)
        route = TradeRouteState('route:a', 'local', 'seat', 100, 0, 40, waypoints=['0,0'], physical_route_id='road')
        sim.state.trade_routes[route.uid] = route
        sim.state.settlements['local'] = SettlementState('local','Farm',0,0,p.x-80,p.y,20,'','','')
        sim.state.settlements['seat'] = SettlementState('seat','Hidden Castle',0,0,p.x+80,p.y,20,'','','',
                                                         prices={'core:wood':4})
        c = self.c = CaravanState('train:1','local','seat',{'core:wood':9},60,sim.clock.minute,
            sim.clock.minute+300,route_id=route.uid,guards=2,leader='Len Wood',home_uid='local',
            market_uid='seat',wagons=1,porters=1,capacity=18)
        sim.state.caravans[c.uid] = c
        sim.settlement_physicalization.caravan_roads = {'road':RoadTrace('0,0',cells)}
        sim.economy.freight.by_road['road'] = {c.uid}
        self.nav = NavigationStack(RouteState('actions','Actions',selected=3,scroll=2))

    def test_projection_does_not_reveal_routes_or_grant_inventory(self):
        sim, p = self.sim, self.sim.player_pos
        before = sim.state.to_dict()
        camera = WorldCamera(WorldFoot(p.x+.5,p.y+.5),640,480,28)
        scene = capture_live_scene(sim,camera)
        crew = [actor for actor in scene.actors if actor.uid.startswith('caravan:')]
        self.assertCountEqual([actor.look.kind for actor in crew],['leader','wagon','ox','porter','guard','guard'])
        self.assertTrue(all(actor.foot.cell in scene.current_cells for actor in crew))
        self.assertEqual(len(list(visible_party(sim,scene.current_cells,2))),2)
        view = caravan_at(sim,p)
        self.assertEqual(view.destination,'Unknown settlement')
        self.assertTrue(view.near)
        self.assertEqual(sim.state.to_dict(),before)
        # Once a cell is out of sight the remainder of the train is concealed.
        sim.visible_tiles_set.discard(pos_key(p.x+2,p.y,0))
        partial, = visible_caravans(sim)
        self.assertEqual([a.look.kind for a in party(partial,scene.current_cells)],['leader'])
        self.assertIsNone(caravan_at(sim,p))

    def test_right_click_purchase_and_action_hub_sale_move_real_cargo(self):
        sim = self.sim
        self.inv.items = {COIN:80}
        cash = self.inv.count(COIN)
        minute = sim.clock.minute
        result = app._world_context_menu(self.ctx,_fake_term(['\r']*5),sim.player_pos)
        self.assertIn('Purchased',result)
        self.assertEqual((self.inv.count('core:wood'),self.c.goods['core:wood']),(1,8))
        self.assertEqual((cash-self.inv.count(COIN),self.c.wealth),(5,65))
        term = _fake_term(['\r','\r','DOWN','\r','\r','\r','\r'])
        result = app._action_palette(self.ctx,term)
        self.assertIn('Sold',result)
        self.assertEqual((self.inv.count('core:wood'),self.c.goods['core:wood']),(0,9))
        self.assertEqual((cash-self.inv.count(COIN),self.c.wealth),(2,62))
        self.assertEqual(sim.clock.minute,minute)

    def test_narrow_paging_cancel_returns_one_level_without_spending(self):
        before = self.sim.state.to_dict()
        stock = dict(self.inv.items)
        keys = ['\r','\r','END','\r','1',' ','ESC','ESC','ESC','ESC']
        term = _fake_term(keys,size=(38,14))
        self.assertIsNone(exchange(self.ctx,term,self.c.uid,self.nav))
        self.assertFalse(term.keys)
        self.assertEqual((self.nav.depth,self.nav.current.selected,self.nav.current.scroll),(1,3,2))
        self.assertEqual(self.sim.state.to_dict(),before)
        self.assertEqual(self.inv.items,stock)
        self.assertIn('Buy 9',term.frames[-3])
        self.assertNotIn('Hidden Castle',''.join(term.frames))
        for page in term.frames:
            self.assertLessEqual(len(page.splitlines()),14)
            self.assertLessEqual(max(map(len,page.splitlines())),38)

    def test_confirmation_is_bound_to_the_actual_leader_location_and_price(self):
        term = _fake_term(['UI_SELECT:0','UI_SELECT:0','UI_SELECT:1','UI_SELECT:0'])
        cmd = exchange(self.ctx,term,self.c.uid,self.nav)
        self.assertEqual(cmd,CaravanTradeCommand(self.ctx.player_id,self.c.uid,'core:wood',2,True,5))
        self.assertEqual(self.nav.depth,1)
        self.assertEqual(self.c.goods['core:wood'],9)
        cash = self.inv.count(COIN)
        self.sim.execute(replace(cmd,unit_price=2))
        self.sim.execute(replace(cmd,actor=self.ctx.player_id+1))
        self.sim.visible_tiles_set.clear()
        self.sim.execute(cmd)
        self.assertEqual(self.c.goods['core:wood'],9)
        self.assertEqual(self.inv.count(COIN),cash)

    def test_live_menu_closes_when_the_leader_moves_out_of_sight(self):
        term = _fake_term([])
        def tick():
            self.sim.clock.minute += 1
            self.sim.visible_tiles_set.clear()
            return 'UI_REDRAW'
        term.read_key = tick
        self.assertIn('out of reach',exchange(self.ctx,term,self.c.uid,self.nav))
        self.assertEqual((self.nav.depth,self.nav.current.selected,self.nav.current.scroll),(1,3,2))
        self.assertEqual(self.c.goods['core:wood'],9)

    def test_road_bends_use_the_tangent_at_each_member_and_never_spawn_off_road(self):
        view, = visible_caravans(self.sim)
        # Leader has rounded a corner. The first cart is still approaching it.
        turn = replace(view,x=0,y=-1,dx=0,dy=-1,trail=((0,0),(-1,0),(-2,0),(-3,0),(-4,0),(-5,0)))
        road = {(x,y,0) for x,y in ((0,-1),*turn.trail)}
        actors = tuple(party(turn,road))
        self.assertEqual(actors[0].look.pose,Pose(0,-1))
        self.assertEqual(actors[2].look.pose,Pose(1,0))
        self.assertTrue(all(actor.foot.cell in road for actor in actors))
        advanced = replace(turn,y=-2,trail=((0,-1),*turn.trail[:-1]))
        later = tuple(party(advanced,road|{(0,-2,0)}))
        self.assertEqual([actor.uid for actor in actors],[actor.uid for actor in later])
        self.assertEqual(later[2].look.pose,Pose(0,-1))

    @unittest.skipUnless(pg,'requires pygame')
    def test_art_direction_motion_and_identity(self):
        view, = visible_caravans(self.sim)
        for kind in ('leader','porter','guard','ox','wagon'):
            headings = set()
            for dx,dy in ((0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1)):
                gait = set()
                for n in range(8):
                    look = member(view,kind,pose=Pose(dx,dy,'walk',n))
                    src = caravan_surface(pg,look)
                    rect = src.get_bounding_rect()
                    self.assertGreater(rect.left,0)
                    self.assertLess(rect.right,src.get_width())
                    self.assertGreaterEqual(rect.bottom,src.get_height()-2)
                    pixels = pg.image.tobytes(src,'RGBA')
                    gait.add(pixels)
                    if not n:
                        headings.add(pixels)
                self.assertGreater(len(gait),1,kind)
            self.assertEqual(len(headings),8,kind)
        self.assertEqual(member(view,'leader'),member(replace(view,x=view.x+1),'leader'))
        self.assertFalse(member(replace(view,goods=()),'wagon').loaded)
        south = replace(view,x=0,y=0,dx=0,dy=1,trail=((0,-1),(0,-2),(0,-3)))
        road = {(0,y,0) for y in (0,-1,-2,-3)}
        team = tuple(party(south,road))
        ox = team[1].look
        self.assertTrue(ox.front_hitch)
        self.assertEqual(caravan_surface(pg,ox).get_height(),64*ox.size[1])
        self.assertFalse(tuple(party(south,road-{(0,-2,0)}))[1].look.front_hitch)
