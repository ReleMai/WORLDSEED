"""Hostile road encounters and the posted watch share ordinary actors and stock."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_dev80_wagons as route, test_frontier_company as frontier
from worldseed.systems import bodyguard, highway, stolen_goods, frontier_actions
from worldseed.systems.interior_state import InteriorActor
from worldseed.ui import strongbox
from worldseed.ui.session import NavigationStack, RouteState


class RoadEncounters(TestCase):
    setUpClass = classmethod(route.RoadsideTests.setUpClass.__func__)
    setUp = route.RoadsideTests.setUp

    def choose(self,*actions):
        depth = self.nav.depth
        with patch("worldseed.ui.caravan_exchange.select_menu",side_effect=("highway",*actions)):
            command = route.exchange(self.ctx,object(),self.c.uid,self.nav)
        self.assertEqual(depth,self.nav.depth)
        return self.sim.execute(command).chat_reply

    def test_demand_transfers_purse_once(self):
        self.c.guards = 0
        cash = self.inv.count(route.COIN)
        self.assertIn('60 copper',self.choose("demand"))
        self.assertEqual(self.c.wealth,0)
        self.assertEqual(cash+60,self.inv.count(route.COIN))

    def test_lift_cargo_and_preserve_owner(self):
        before = self.inv.count("core:wood")
        with patch.object(highway,"hash_u64",return_value=0):
            self.assertIn('wagon',self.choose("cargo_raid","steal:core:wood"))
        self.assertEqual(self.inv.count("core:wood"),before+1)
        self.assertEqual(self.c.goods["core:wood"],8)
        self.assertEqual(stolen_goods.count(self.sim.state,"core:wood",owner=self.c.uid),1)

    def test_attack_escort_transfers_cargo_once_and_closes_trade(self):
        self.assertIn('breaks ranks',self.choose('crew','attack:guard1'))
        self.assertEqual(self.c.status,'lost')
        self.assertFalse(self.c.goods)
        self.assertFalse(self.c.wealth)
        state = self.sim.state
        self.assertEqual(state.npcs[state.tactical_foe].occupation,"guard")
        self.assertTrue(self.sim.combat_active())
        leader, = (n for n in state.npcs.values() if n.name==self.c.leader)
        self.assertEqual((leader.inventory["core:wood"],leader.wealth),(9,60))
        self.assertIn('out of reach',highway.act(self.sim,self.c.uid,'attack:leader'))


class DistrictSecurity(TestCase):
    setUpClass = classmethod(frontier.DistrictTests.setUpClass.__func__)
    setUp = frontier.DistrictTests.setUp

    def test_mayor_has_three_posts_and_outside_sentry(self):
        s = self.sim
        plan=s.interiors.prepare_workplace(self.d["sites"]["mayoral_manor"])
        detail=[n for n in s.state.npcs.values() if n.occupation=="guard"
                and n.workplace_id==plan.building_id]
        self.assertCountEqual([n.backstory["detail"] for n in detail],["0","1","2","street"])
        self.assertEqual(len({bodyguard.station(plan,str(i)) for i in range(3)}),3)
        frontier_actions._challenge(s,self.d,detail[0],"withdraw")
        self.assertGreater(s.state.watch[self.local.uid]["chase"],s.clock.minute)
        self.assertFalse(s.state.tactical_foe)

    def test_on_duty_guards_enter_and_respond_to_an_indoor_assault(self):
        from worldseed.systems import custody, assault_response, watch_patrol
        s=self.sim
        manor=self.d["sites"]["mayoral_manor"]
        office=[n for n in s.state.npcs.values() if n.workplace_id==manor]
        plan=s.interiors.prepare_workplace(manor)
        for n in office:
            if n.occupation=="mayor":
                custody.outdoor(s,n,s.clock.minute)
        guards=[n for n in office if n.occupation=="guard" and n.uid in s.state.interior_actors]
        self.assertEqual(len(guards),3)
        mayor=next(n for n in office if n.occupation!="guard")
        actor=s.state.interior_actors[guards[0].uid]
        self.assertEqual(actor.space_id,plan.uid)
        s.interiors._put_actor("player",InteriorActor(plan.uid,actor.x,actor.y-510))
        assault_response.report(s,mayor,"assault")
        self.assertGreater(s.state.watch[self.local.uid]["chase"],s.clock.minute)
        with patch("worldseed.systems.encounter._respond_one") as strike:
            watch_patrol.indoor(s.interiors,guards[0],actor,plan,s.clock.minute)
            strike.assert_called_once()

    def test_frontier_box_stays_open_for_second_stack(self):
        s = self.sim
        self.d["member"]=True
        plan=s.interiors.prepare_workplace(self.d["sites"]["loot_tent"])
        f=next(f for f in plan.furniture if f.uid.startswith("frontier:"))
        spot=s.interiors.fixture_target(plan,f)
        s.interiors._put_actor("player",InteriorActor(plan.uid,*spot))
        nav=NavigationStack(RouteState("room","Room"))
        ctx=SimpleNamespace(sim=s,player_id=s.player_id)
        items=list(self.d["loot"])[:2]
        before=[self.inv.count(i) for i in items]
        with patch.object(strongbox,"select_menu",side_effect=[*("take:"+i for i in items),None]) as menu:
            strongbox.browse(ctx,object(),nav,plan,f)
        self.assertEqual(menu.call_count,3)
        self.assertEqual(nav.current.route_id,"room")
        self.assertEqual([self.inv.count(i) for i in items],[n+1 for n in before])
