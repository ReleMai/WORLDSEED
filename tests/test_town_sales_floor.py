"""A prepared tavern bar and market counter expose their actual bound goods."""
from unittest import TestCase

from tests import test_dev90_chat as chat
from tests.test_room_groups import sample
from worldseed.systems import market_counter, personal_trade
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.state import PropertyState


class SalesFloorTests(TestCase):
    setUp = chat.ChatTests.setUp

    def prepare(self, kind):
        sim = self.sim
        floors, _ = sample(kind,5,5,False)
        plan = floors[0]
        sim.state.interiors.update({p.uid:p for p in floors})
        sim.state.properties[plan.building_id] = PropertyState(
            plan.building_id,self.town.uid,"workshop",self.town.uid,300,5,2)
        sim.interiors._furnish_prepared(floors)
        return plan

    def test_counter_has_drinks_and_keeps_the_label_on_revisit(self):
        plan = self.prepare("inn")
        bar = next(f for f in plan.furniture if f.piece_id == "core:tavern_counter_piece")
        store = self.sim.interiors._storage_by_space[plan.uid][bar.uid]
        self.assertEqual(store.name,"Brass-tapped tavern bar")
        self.assertFalse(store.locked)
        self.assertEqual(set(store.items), {"core:"+key for key in
                         ("brown_ale","hop_beer","red_wine","rye_whiskey")})
        from worldseed.systems.taverns import stores
        self.assertIn(store, list(stores(self.sim, plan)))
        del store.items["core:hop_beer"]
        self.sim.interiors._furnish_prepared([plan])
        self.assertNotIn("core:hop_beer",store.items)
        self.assertEqual(store.name,"Brass-tapped tavern bar")

    def test_old_paper_only_bar_keeps_paper_and_is_corrected_only_once(self):
        plan = self.prepare("inn")
        bar = next(f for f in plan.furniture if f.piece_id == "core:tavern_counter_piece")
        store = self.sim.interiors._storage_by_space[plan.uid][bar.uid]
        store.name = "Desk"
        store.seeded_from_settlement = False
        store.items = {"core:parchment": 1}
        self.sim.interiors._furnish_prepared([plan])
        self.assertEqual(store.items["core:parchment"], 1)
        self.assertEqual(store.items["core:brown_ale"], 1)
        self.assertEqual(store.name, "Brass-tapped tavern bar")
        store.items = {"core:parchment": 1}
        self.sim.interiors._furnish_prepared([plan])
        self.assertEqual(store.items, {"core:parchment": 1})

    def test_assigned_merchant_walks_to_desk_and_quotes_actual_stock(self):
        sim, seller = self.sim,self.target
        self.town.stocks = {"core:"+key:12 for key in ("coal","iron_ore","flour","fiber","wood")}
        plan = self.prepare("market")
        desk = next(f for f in plan.furniture if f.piece_id=="core:market_stall_piece")
        seller.workplace_id = plan.building_id
        clerk = InteriorActor(plan.uid,plan.entry_x,plan.entry_y)
        visitor = InteriorActor(plan.uid,*sim.interiors.fixture_faces(desk)[0])
        sim.interiors._put_actor("player",visitor)
        sim.interiors._put_actor(seller.uid,clerk)
        for _ in range(40):
            self.assertTrue(market_counter.attend(sim.interiors,seller,plan,clerk))
        self.assertLess(clerk.y,desk.y)
        self.assertTrue(market_counter.across_desk(sim,seller,visitor,clerk))
        room = market_counter.counter(sim,seller)
        offers = personal_trade.offers(sim,seller,"buy")
        self.assertGreaterEqual(len(offers),4)
        self.assertEqual({o.item:o.quantity for o in offers},room.items)
        self.assertTrue(all(o.container==room.uid for o in offers))
        for iid, qty in room.items.items():
            self.assertEqual(qty+self.town.stocks[iid],12)

    def test_capital_smith_tools_move_from_real_stocks_to_the_counter_once(self):
        from worldseed.systems import merchant_counters, smith_shop
        self.town.is_capital = True
        merchant_counters.founding_stock(self.town, self.sim.registry, self.sim.seed)
        initial = dict(self.town.stocks)
        plan = self.prepare("market")
        room = self.sim.interiors._storage_by_space[plan.uid][plan.uid + ":furnishing:market_stock"]
        for iid in (smith_shop.TONGS, smith_shop.HAMMER, smith_shop.ARMOR_HAMMER):
            self.assertGreater(room.items[iid], 0)
            self.assertEqual(room.items[iid] + self.town.stocks[iid], initial[iid])
        remaining = dict(self.town.stocks)
        self.sim.interiors._furnish_prepared([plan])
        self.assertEqual(remaining, self.town.stocks)
