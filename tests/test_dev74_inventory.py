import unittest

from tests import test_survival_trade as trade
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.systems.pack_load import PackLoad, player_load
from worldseed.systems.state import LivingWorldState
from worldseed.ui.stock_browser import compare_equipped, visible_stacks
from worldseed.ui.trade_menu import choose_trade
from worldseed.ui.session import NavigationStack, RouteState


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg=ContentRegistry.load(DATA_DIR)

    def test_volume_weight_and_worn_gear(self):
        state = LivingWorldState()
        item = self.reg.items["core:wood"]
        state.player_equipment["back"]="core:wood"
        inv = Inventory({"core:wood":2})
        load = player_load(state,self.reg,inv)
        self.assertEqual(load.mass,3*item.mass_g)
        self.assertEqual(load.volume,2*item.volume_ml)
        self.assertEqual(PackLoad(50,100,50,100).extra_stamina,0)
        self.assertEqual(PackLoad(50,101,50,100).extra_stamina,1)
        self.assertEqual(PackLoad(90000,100,50,100).extra_stamina,4)

    def test_rank_and_match_material_and_compare_readied_weapon(self):
        reg=self.reg
        blades=[i for i in reg.items.values() if i.weapon_damage and i.material][:2]
        state=LivingWorldState()
        state.player_readied_weapon=blades[0].id
        self.assertIn(blades[0].name,compare_equipped(blades[1],reg,state))
        rows={i.id:dict(name=i.name,count=n,category=i.category) for n,i in enumerate(blades,1)}
        self.assertEqual(visible_stacks(reg,rows,order="Count")[0][0],blades[1].id)
        query=blades[0].material.replace("_"," ").upper()
        self.assertIn(blades[0].id,dict(visible_stacks(reg,rows,query=query)))
        self.assertFalse(visible_stacks(reg,rows,query="nonexistent"))

    def test_market_search_preserves_parent_and_filters_before_quote(self):
        case=trade.SurvivalTradeTests()
        case.setUp()
        term=trade.MarketKeys(["/","p","e","a","r","\r","\r","ESC","ESC"])
        term.present=lambda text:None
        nav=NavigationStack(RouteState("market","Market",selected=2,scroll=1))
        self.assertIsNone(choose_trade(case.ctx,term,case.town,"buy",nav))
        self.assertEqual([f[1] for f in term.frames],["fish","pear","1","pear"])
        self.assertEqual((nav.depth,nav.current.selected,nav.current.scroll),(1,2,1))
        case.execute.assert_not_called()

    def test_market_other_pane_selects_a_real_stack_without_trading(self):
        from types import SimpleNamespace
        case=trade.SurvivalTradeTests()
        case.setUp()
        case.ctx.sim.clock=SimpleNamespace(minute=41)
        term=trade.MarketKeys(['UI_ACTION:peer:wood','\r','ESC','UI_ACTION:peer:pear','ESC'])
        term._floating_feature_shell=True
        nav=NavigationStack(RouteState('market','Market',selected=2))
        self.assertIsNone(choose_trade(case.ctx,term,case.town,"buy",nav))
        self.assertEqual([f[1] for f in term.frames],['fish','wood','1','wood','pear'])
        self.assertEqual((nav.depth,nav.current.selected),(1,2))
        case.execute.assert_not_called()

    def test_trade_ranking_survives_quantity_back_and_can_sort_barter_too(self):
        case=trade.SurvivalTradeTests()
        case.setUp()
        case.town.stocks["pear"]=20
        term=trade.MarketKeys(["o","o","o","o","\r","ESC","ESC"])
        nav=NavigationStack(RouteState("market","Market"))
        self.assertIsNone(choose_trade(case.ctx,term,case.town,"buy",nav))
        self.assertEqual([f[1] for f in term.frames][-3:],["pear","1","pear"])
        self.assertEqual(nav.depth,1)
        term=trade.MarketKeys(["o","o","o","o","ESC"])
        self.assertIsNone(choose_trade(case.ctx,term,case.town,"barter",nav))
        self.assertEqual(term.frames[-1][1],"wood")
        case.execute.assert_not_called()
