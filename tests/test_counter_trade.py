"""Retained market panels, remote wards and paid private stack transfers."""
import os
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_dev80_wagons as wagons
from tests import test_dev90_chat as chat
from tests.test_ui_rc2 import _fake_term
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.sim.commands import BuyCommand, CaravanTradeCommand, ConverseCommand, SellCommand
from worldseed.systems import market_access, meal_quality, personal_trade
from worldseed.systems.state import ContainerState
from worldseed.ui.caravan_exchange import exchange
from worldseed.ui.counter_trade import trade_with_person
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.trade_menu import choose_trade
from worldseed.world.regional_plan import StructurePlanState


BREAD = "core:bread"
COIN = personal_trade.COIN


def panel(case, keys):
    os.environ.setdefault("SDL_VIDEODRIVER","dummy")
    os.environ.setdefault("SDL_AUDIODRIVER","dummy")
    from worldseed.ui.pygame_terminal import PygameTerminal
    term = PygameTerminal(640,480)
    term.enter()
    case.addCleanup(term.restore)
    steps = iter(keys)
    frames = []
    draw = term.present_feature_menu
    def render(mode,title,rows,selected,**kwargs):
        draw(mode,title,rows,selected,**kwargs)
        data = kwargs['data']
        frames.append((mode,data.get('quantity'),rows[selected].label))
    def key():
        action = next(steps)
        if action.startswith('UI_'):
            targets = {key:box for box,key in term._pointer_targets}
            box = targets[action]
            case.assertTrue(term.screen.get_rect().contains(box))
            case.assertEqual(term._hit_token(box.center),action)
        return action
    term.present_feature_menu,term.read_key = render,key
    return term, frames


class CounterTests(TestCase):
    setUp = chat.ChatTests.setUp
    graphical = chat.ChatTests.graphical

    def booth(self):
        n,town,sim = self.target,self.town,self.sim
        town.x += 80
        town.property_owners['booth'] = n.uid
        n.workplace_id = 'booth'
        sim.state.discovered_settlements.append(town.uid)
        site = StructurePlanState('booth','ward','core:generated_market','market',
                                  building_form='street_stall',footprint=[(n.x,n.y)])
        hall = StructurePlanState('hall','ward','core:generated_market','market',building_form='shop')
        skeleton = SimpleNamespace(structures=[hall,site])
        physical = sim.settlement_physicalization
        physical._skeletons[town.uid] = skeleton
        physical._structures[site.uid] = site
        self.enterContext(patch.object(physical,'destination_for',return_value=WorldPos(town.x,town.y)))
        return site

    def test_remote_booth_can_trade_without_access_to_a_distant_hall(self):
        site = self.booth()
        sim,town = self.sim,self.town
        self.assertIs(app._near_market(sim),town)
        self.assertIs(market_access.stall_keeper(sim,town,site),self.target)
        town.stocks[BREAD] = 4
        town.wealth = 200
        sim._buy(BuyCommand(1,town.uid,BREAD,2))
        self.assertEqual(town.stocks[BREAD],2)
        sim._sell(SellCommand(1,town.uid,BREAD,1))
        self.assertEqual(town.stocks[BREAD],3)
        self.target.x += 8
        self.assertIsNone(market_access.stall_keeper(sim,town,site))
        site.destroyed = True
        self.assertIsNone(app._near_market(sim))
        sim._buy(BuyCommand(1,town.uid,BREAD,1))
        self.assertEqual(town.stocks[BREAD],3)

    def test_visible_booth_is_a_visit_and_clicking_its_counter_opens_the_owner_panel(self):
        from worldseed.systems.physicalization import PhysicalizedSettlementCell
        site = self.booth()
        sim,town = self.sim,self.town
        town.name = "Lakeside"
        sim.state.discovered_settlements.remove(town.uid)
        pos = sim.player_pos.moved(0,2)
        site.footprint.append((pos.x,pos.y))
        cell = PhysicalizedSettlementCell(pos.x,pos.y,town.uid,structure_id=site.uid,
                                          fixture_piece_id="core:market_stall_piece")
        physical = sim.settlement_physicalization
        with patch.object(physical,"cell_at",side_effect=lambda p:cell if p==pos else None):
            self.assertIsNone(app._near_market(sim))
            with patch.object(sim,"visibility_radius",return_value=2), patch.object(sim,"_visible_from",return_value=True):
                sim._discover(sim.player_pos)
            self.assertIs(app._near_market(sim),town)
            self.assertIn(town.uid,sim.state.visited_settlements)
            term,frames = panel(self,["ESC"])
            rows,signature = app._world_context_menu(self.ctx,term,pos,preview=True)
            key = "use_market_here"
            selected = (key,dict(rows)[key],signature)
            before = deepcopy(sim.state.to_dict())
            app._world_context_menu(self.ctx,term,pos,selected_layer=selected)
            self.assertEqual(before,sim.state.to_dict())
            self.assertEqual(frames[0][0],"market_goods")
            self.assertIn("Rustic Bread",frames[0][2])

    def test_chat_buys_graded_lot_from_named_counter_and_returns_to_goods(self):
        self.booth()
        sim,n = self.sim,self.target
        n.inventory.clear()
        box = ContainerState("box",n.x,n.y,0,n.uid,50000,50000,kind="property",
                             property_id=n.workplace_id,settlement_id=self.town.uid)
        sim.state.containers[box.uid] = box
        box.items = {BREAD:21}
        self.town.prices[BREAD] = 5
        meal_quality.mark(sim.state,'container:box',BREAD,1,93)
        lot, = personal_trade.offers(sim,n,'buy')
        price = personal_trade.total(sim,n,lot,True,13)
        self.assertLess(price,13*lot.price)
        before = self.inv.count(COIN)
        frames = self.graphical(['UI_SELECT:1','UI_SELECT:0','UI_SELECT:0','1','3',
                                 'UI_SELECT:1','ESC','ESC','ESC'])
        self.assertEqual([f[0].get('quantity') for f in frames[3:6]], [1,1,13])
        self.assertEqual(frames[6][0]['topic'],'buy')
        self.assertEqual((box.items[BREAD],self.inv.count(BREAD)),(8,13))
        self.assertEqual(self.inv.count(COIN),before-price)
        self.assertEqual(n.wealth,50+price)
        self.assertEqual(meal_quality.next_grade(sim.state,'player',BREAD),93)
        self.assertFalse(self.town.stocks)

    def test_bad_quantity_wrong_counter_and_stale_purse_cannot_move_goods(self):
        sim,n = self.sim,self.target
        self.inv.add(BREAD,10)
        n.wealth = 300
        lot = next(lot for lot in personal_trade.offers(sim,n,'sell') if lot.item == BREAD)
        price = personal_trade.total(sim,n,lot,False,7)
        cmd = ConverseCommand(1,n.uid,'sell',BREAD,price,7,'')
        before = deepcopy((self.inv.items,n.inventory,n.wealth))
        for bad in (replace(cmd,amount=False),replace(cmd,amount=0),replace(cmd,amount=11),
                    replace(cmd,copper=price+1),replace(cmd,container_uid='moved')):
            sim.execute(bad)
            self.assertEqual(before,(self.inv.items,n.inventory,n.wealth))
        n.wealth = price-1
        sim.execute(cmd)
        self.assertEqual(before[:2],(self.inv.items,n.inventory))
        n.wealth = price
        sim.execute(cmd)
        self.assertEqual((self.inv.count(BREAD),n.inventory[BREAD],n.wealth),(3,9,0))
        self.assertEqual(self.inv.count(COIN),before[0][COIN]+price)

    def test_graphical_public_max_increment_and_exact_entry_only_confirm_final_value(self):
        self.town.stocks = {BREAD:14}
        self.town.prices = {BREAD:2}
        before = deepcopy((self.inv.items,self.sim.state.to_dict()))
        term,frames = panel(self,['UI_SELECT:0','UI_ACTION:amount:max','UI_ACTION:amount:-10',
                                  'UI_ACTION:amount:+1','9','9','\r','BACKSPACE','UI_SELECT:1'])
        nav = NavigationStack(RouteState('market','Market'))
        cmd = choose_trade(self.ctx,term,self.town,'buy',nav)
        self.assertEqual([f[1] for f in frames],[None,1,14,4,5,9,99,99,9])
        self.assertEqual(cmd,BuyCommand(1,self.town.uid,BREAD,9))
        self.assertEqual(before,(self.inv.items,self.sim.state.to_dict()))

    def test_swapping_sides_and_escaping_preserves_the_parent_and_the_purses(self):
        self.inv.add(BREAD,5)
        price = next(row.price for row in personal_trade.offers(self.sim,self.target,'sell') if row.item == BREAD)
        self.target.wealth = 2*price
        nav = NavigationStack(RouteState('chat','Chat',selected=2,scroll=4))
        before = deepcopy((nav.snapshot(),self.inv.items,self.sim.state.to_dict()))
        term,frames = panel(self,['UI_ACTION:peer:'+BREAD,'UI_SELECT:0','RIGHT','RIGHT','ESC','ESC'])
        trade_with_person(self.ctx,term,nav,self.target,'buy')
        self.assertEqual([row[1] for row in frames[2:5]],[1,2,2])
        self.assertEqual(before,(nav.snapshot(),self.inv.items,self.sim.state.to_dict()))

    def test_terminal_exact_amount_reviews_total_without_listing_a_huge_stack(self):
        self.town.stocks = {BREAD:100000}
        self.inv.items[COIN] = 1000000
        nav = NavigationStack(RouteState('market','Market'))
        term = _fake_term(['\r','END','UP','\r','7','3','\r','\r'],size=(42,14))
        cmd = choose_trade(self.ctx,term,self.town,'buy',nav)
        self.assertEqual(cmd.amount,73)
        for frame in term.frames:
            self.assertLessEqual(len(frame.splitlines()),14)
            self.assertLessEqual(max(map(len,frame.splitlines())),42)


class WagonPanelTests(TestCase):
    setUpClass = classmethod(wagons.RoadsideTests.setUpClass.__func__)
    setUp = wagons.RoadsideTests.setUp

    def test_wagon_uses_the_same_order_editor_and_preserves_cargo_until_dispatch(self):
        term,frames = panel(self,['UI_SELECT:0','UI_SELECT:0','7','UI_SELECT:1'])
        before = self.nav.snapshot()
        command = exchange(self.ctx,term,self.c.uid,self.nav)
        self.assertEqual([f[0] for f in frames],['caravan_exchange','market_goods','market_order','market_order'])
        self.assertEqual(command,CaravanTradeCommand(self.sim.player_id,self.c.uid,'core:wood',7,True,5))
        self.assertEqual(self.c.goods['core:wood'],9)
        self.assertEqual(before,self.nav.snapshot())
