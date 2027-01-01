"""Town business starts at the desk. Waiting letters contain no stock or cash."""
from unittest import TestCase
from unittest.mock import patch
from tests import test_dev80_freight as freight
from tests.test_room_groups import sample
from worldseed.systems import custody
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.interiors import InteriorSystem
from worldseed.systems.state import NPCState, LivingWorldState


class MayorOfficeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        freight.FreightTests.setUpClass()

    def setUp(self):
        self.market = f = freight.FreightTests()
        f.setUp()
        f.b.stocks[freight.BREAD] = 10000
        self.plan = p = sample("mayoral_manor", 5, 5, True)[0][0]
        self.mayor = NPCState("office:V:mayor", "Edda", 48, "mayor", [], 10, 10, 0, "V", "F",
                              backstory={"post":p.function, "district":"V"})
        f.state.npcs[self.mayor.uid] = self.mayor
        f.state.frontier["V"] = {"captives":{}}
        self.interiors = InteriorSystem(f.sim)
        self.actor = InteriorActor(p.uid, p.entry_x, p.entry_y)
        self.desk = next(f for f in p.furniture if "frontier_mayoral_manor" in f.piece_id)

    def advance(self, minute):
        self.market.state.clock_minute = minute
        self.assertTrue(custody.duty(self.interiors, self.mayor, self.actor, self.plan, minute))

    def test_requisition_and_weekly_budget_are_conserved(self):
        f = self.market
        money = f.a.wealth
        self.advance(480)
        self.assertEqual(self.actor.action,"walking")
        self.assertFalse(f.state.freight_orders)
        for minute in range(481,515):
            self.advance(minute)
        self.assertEqual(self.actor.action,"mayor_write")
        self.assertLess(self.actor.y, self.desk.y)
        self.assertEqual(len(f.state.freight_orders), 1)
        order = next(iter(f.state.freight_orders.values()))
        self.assertEqual((order.item_id,order.guild,order.paid), (freight.BREAD,"commons",0))
        self.assertEqual(self.mayor.backstory["letter_to"], f.b.uid)
        self.assertEqual(f.b.stocks[freight.BREAD],10000)
        self.assertEqual(f.a.stocks.get(freight.BREAD,0),0)
        self.assertEqual(f.a.wealth+sum(f.a.guild_funds.values()), money)
        purse = f.a.guild_funds.copy()
        self.advance(540)
        self.assertEqual(self.actor.action,"mayor_count")
        self.assertEqual(f.a.guild_funds,purse)
        del f.state.freight_orders[order.uid]
        # A reload in the afternoon cannot issue a second letter.
        record = LivingWorldState(npcs={self.mayor.uid:self.mayor})
        self.mayor = LivingWorldState.from_dict(record.to_dict()).npcs[self.mayor.uid]
        self.advance(600)
        self.assertFalse(f.state.freight_orders)

    def test_no_order_over_blocked_or_hostile_roads(self):
        f = self.market
        self.actor.x,self.actor.y = self.interiors.fixture_target(self.plan,self.desk)
        f.state.route_infrastructure["line"].blocked=True
        self.advance(480)
        self.assertFalse(f.state.freight_orders)
        f.state.route_infrastructure["line"].blocked=False
        f.b.faction_id="enemy"
        f.state.factions["F"].at_war=["enemy"]
        self.advance(1440+480)
        self.assertFalse(f.state.freight_orders)

    def test_clerk_side_precedes_general_fixture_search(self):
        # Blood replaces the general four-face approach, which prefers south.
        front, _, staff, _ = self.interiors.fixture_faces(self.desk)
        with patch.object(self.interiors, "fixture_use_position", return_value=front):
            self.assertEqual(self.interiors.fixture_target(self.plan, self.desk), staff)
            self.desk.piece_id="core:writing_desk_piece"
            self.assertEqual(self.interiors.fixture_target(self.plan, self.desk), front)
