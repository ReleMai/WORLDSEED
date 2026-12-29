"""The live conversation menu and its physical command boundaries."""
import os
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed.app import _talk_action
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import ConverseCommand
from worldseed.systems import conversation, personal_trade
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect
from worldseed.systems.state import LivingWorldState, SettlementState, TradeRouteState

COIN = personal_trade.COIN


class ChatTests(TestCase):
    def setUp(self):
        sim, guard, target, _ = training_ground(self)
        self.sim, self.guard, self.target = sim, guard, target
        self.inv = sim.entities.get(1, Inventory)
        self.ctx = SimpleNamespace(sim=sim, player_id=1, registry=sim.registry, entities=sim.entities)
        self.town = SettlementState("home", "Oakmead", 0, 0, 9, 9, 20, "", "", "")
        self.other = SettlementState("away", "Red Hill", 1, 0, 300, 10, 30, "", "", "")
        sim.state.settlements = {t.uid:t for t in (self.town, self.other)}
        self.guard.settlement_id = self.target.settlement_id = self.town.uid
        self.target.occupation = "merchant"
        self.target.inventory = {"core:bread":2, "core:book":1}
        self.inv.add(COIN, 200)
        self.target.wealth = 50

    def ask(self, subject, iid="", price=0):
        return self.sim.execute(ConverseCommand(1,self.target.uid,subject,iid,price)).chat_reply

    def inside(self):
        plan = InteriorPlan("house","building","door",9,9,0,6000,5000,"Copper Lantern","inn")
        self.sim.state.interiors[plan.uid] = plan
        put = self.sim.interiors._put_actor
        put("player",InteriorActor(plan.uid,1200,1000))
        put(self.target.uid,InteriorActor(plan.uid,2200,1000))
        return plan

    def test_only_answers_disclose_the_subject_and_current_conditions(self):
        sim = self.sim
        sim.state.trade_routes["road"] = TradeRouteState("road","home","away",290,50,2)
        self.target.hunger = 80
        self.assertIn("Hungry", self.ask("well"))
        self.assertFalse(sim.state.discovered_settlements)
        self.assertIn("Oakmead", self.ask("place"))
        self.assertNotIn("away", sim.state.discovered_settlements)
        reply = self.ask("roads")
        for expected in ("east", "Red Hill", "dangerous"):
            self.assertIn(expected, reply)
        self.assertIn("away", sim.state.place_reports)
        self.assertNotIn("away", sim.state.visited_settlements)
        with patch.object(sim.environment.weather, "at", return_value={"storm_intensity":60}):
            self.assertIn("storm", self.ask("conditions"))
        self.target.x = 200
        self.assertNotIn("Oakmead", self.ask("place"))

    def test_public_directions_on_site_do_not_disclose_hidden_trade_routes(self):
        self.target.traits.append("suspicious")
        self.sim.state.trade_routes["road"] = TradeRouteState("road","home","away",290,50,2)
        self.assertIn(self.town.name,self.ask("place"))
        self.assertNotIn(self.other.name,self.ask("roads"))
        self.assertNotIn(self.other.uid,self.sim.state.place_reports)
        self.town.x = 500
        self.assertNotIn(self.town.name,self.ask("place"))

    def test_friendship_budget_family_privacy_and_help(self):
        npc = self.target
        stranger = self.guard.uid
        self.sim.state.discovered_npcs.remove(stranger)
        self.sim.state.introduced_npcs.remove(stranger)
        npc.spouse_uid = stranger
        self.assertNotIn(self.guard.name, self.ask("family"))
        self.ask("work")
        rel = npc.relationships["player"]
        before = rel.copy()
        self.ask("well")
        self.assertEqual(rel, before)
        rel["trust"] = 8
        self.assertIn(self.guard.name, self.ask("family"))
        self.assertNotIn(stranger, self.sim.state.introduced_npcs)
        self.inv.add("core:bread",1)
        npc.hunger = 90
        self.assertIn("needed", self.ask("gift","core:bread"))
        self.assertEqual(npc.inventory["core:bread"], 3)
        self.assertFalse(self.inv.count("core:bread"))
        self.assertGreater(rel["trust"], 8)
        self.assertNotIn("needed", self.ask("gift","core:bread"))

    def test_both_sides_of_trade_conserve_stock_coin_and_protected_goods(self):
        sim, npc = self.sim, self.target
        quote, = personal_trade.offers(sim,npc,"buy")
        self.assertEqual(quote.item,"core:bread")
        npc.tasks.append({"shipment_uid":"shipment"})
        self.assertFalse(personal_trade.offers(sim,npc,"buy"))
        npc.tasks.clear()
        npc.inventory["core:bread"] = 1
        npc.inventory["core:iron_sword"] = 1
        npc.equipment["hand"] = "core:iron_sword"
        npc.hunger = 90
        self.assertFalse(personal_trade.offers(sim,npc,"buy"))
        npc.equipment.clear()
        npc.inventory["core:bread"] = 2
        before = deepcopy(sim.state.to_dict())
        self.assertIn("changed",self.ask("buy",quote.item,quote.price+1))
        self.assertEqual(before,sim.state.to_dict())
        self.assertIn("copper",self.ask("buy",quote.item,quote.price))
        self.assertEqual(self.inv.count(quote.item),1)
        self.assertEqual(npc.inventory[quote.item],1)
        sell = next(lot for lot in personal_trade.offers(sim,npc,"sell") if lot.item==quote.item)
        self.ask("sell",sell.item,sell.price)
        self.assertEqual(self.inv.count(quote.item),0)
        self.assertEqual(npc.inventory[quote.item],2)
        self.assertEqual(self.inv.count(COIN)+npc.wealth,250)
        self.assertEqual(npc.inventory["core:book"],1)
        self.assertFalse(self.town.stocks)

    def test_threat_consequence_and_reload_cannot_double_charge(self):
        self.target.pain = 60
        self.sim.state.player_skills["melee"] = 10
        reply = self.ask("threat")
        self.assertIn("copper",reply)
        self.assertEqual(self.inv.count(COIN)+self.target.wealth,250)
        self.assertEqual(self.sim.state.player_crime_heat["home"],12)
        self.assertLess(self.target.relationships["player"]["trust"],0)
        restored = LivingWorldState.from_dict(self.sim.state.to_dict())
        old = restored.npcs[self.target.uid]
        self.assertEqual(self.target.relationships,old.relationships)
        self.sim.state.npcs[self.target.uid] = old
        before = self.inv.count(COIN)
        self.ask("threat")
        self.assertEqual(self.inv.count(COIN),before)

    def test_refusing_guard_stands_ground_and_reports(self):
        self.target.occupation = "guard"
        self.target.skills["melee"] = 20
        self.assertIn("nothing",self.ask("threat"))
        self.assertEqual(self.sim.state.tactical_foe,self.target.uid)
        self.assertEqual(self.inv.count(COIN),200)
        self.assertIsNone(conversation.speaker(self.sim,self.target.uid))

    def test_interior_strike_uses_actor_space_stamina_and_counter_only(self):
        sim = self.sim
        plan = self.inside()
        self.assertIn("Copper Lantern", self.ask("place"))
        wall = InteriorRect(1700,0,80,2000)
        plan.walls.append(wall)
        self.assertIsNone(conversation.speaker(sim,self.target.uid))
        before = deepcopy(sim.state.to_dict())
        self.ask("punch")
        self.assertEqual(before, sim.state.to_dict())
        plan.walls.clear()
        was = sim.clock.minute
        vit = sim.entities.get(1,Vitals)
        stamina = vit.stamina
        self.assertIn("Jab", self.ask("punch"))
        self.assertEqual(sim.clock.minute,was+1)
        self.assertLess(vit.stamina,stamina)
        self.assertFalse(sim.state.tactical_foe)
        self.assertEqual(sim.state.player_crime_heat["home"],14)
        incident = next(iter(sim.state.security_incidents.values()))
        self.assertNotIn(self.guard.uid,incident.witness_uids)

    def test_interior_consequences_only_reach_visible_witnesses(self):
        plan = self.inside()
        self.sim.interiors._put_actor(self.guard.uid,InteriorActor(plan.uid,1200,2000))
        self.ask("threat")
        incident = next(iter(self.sim.state.security_incidents.values()))
        self.assertIn(self.guard.uid,incident.witness_uids)
        self.assertFalse(self.sim.state.tactical_foe)

    def graphical(self, keys):
        os.environ.setdefault("SDL_VIDEODRIVER","dummy")
        os.environ.setdefault("SDL_AUDIODRIVER","dummy")
        from worldseed.ui.pygame_terminal import PygameTerminal
        term = PygameTerminal(640,480)
        term.enter()
        self.addCleanup(term.restore)
        scripted = iter(keys)
        frames = []
        present = term.present_feature_menu
        def paint(mode, title, rows, selected, **kw):
            present(mode,title,rows,selected,**kw)
            frames.append((kw["data"].copy(),rows[selected].key))
        def read():
            key = next(scripted)
            targets = {token:r for r,token in term._pointer_targets}
            if key.startswith("UI_"):
                self.assertTrue(term.screen.get_rect().contains(targets[key]))
                self.assertEqual(term._hit_token(targets[key].center),key)
            return key
        term.present_feature_menu = paint
        term.read_key = read
        _talk_action(self.ctx,term,self.target.uid)
        self.assertEqual(list(scripted),[])
        return frames

    def test_narrow_real_gui_cancel_trade_and_backtrack_is_observational(self):
        before = deepcopy(self.sim.state.to_dict())
        frames = self.graphical(["UI_SELECT:1","UI_SELECT:0","UI_SELECT:0","ESC","ESC","ESC",
                                 "UI_SELECT:3","UI_SELECT:1","ESC","ESC","ESC"])
        self.assertEqual([data["topic"] for data,key in frames[:7]],
                         ["chat","trade","buy","confirm","buy","trade","chat"])
        self.assertEqual(frames[6][1],"trade")
        self.assertEqual(frames[-1][1],"confront")
        self.assertEqual(before,self.sim.state.to_dict())

    def test_real_gui_spends_only_confirmed_price_and_returns_to_goods(self):
        offer, = personal_trade.offers(self.sim,self.target,"buy")
        before = self.inv.count(COIN)
        frames = self.graphical(["UI_SELECT:1","UI_SELECT:0","UI_SELECT:0","UI_SELECT:1","ESC","ESC","ESC"])
        self.assertEqual(frames[4][0]["topic"],"buy")
        self.assertEqual(self.inv.count(COIN),before-offer.price)
        self.assertEqual(self.target.inventory[offer.item],1)

    def test_real_gui_retains_selected_question_and_pages_long_text(self):
        self.target.occupation = "artisan " * 140
        frames = self.graphical(["UI_SELECT:2","UI_SELECT:1","UI_ACTION:transcript_next","ESC","ESC"])
        self.assertGreater(frames[2][0]["transcript_pages"],1)
        self.assertEqual(frames[3][0]["transcript_page"],1)
        self.assertEqual(frames[3][1],"work")
        self.assertEqual(frames[4][1],"personal")

    def test_real_gui_both_rooms_honor_explicit_introduction(self):
        self.inside()
        self.sim.state.introduced_npcs.remove(self.target.uid)
        frames = self.graphical(["UI_SELECT:0","UI_SELECT:0","UI_SELECT:0","ESC","ESC"])
        self.assertEqual(frames[0][0]["speaker"],"Stranger")
        self.assertEqual(frames[1][0]["speaker"],self.target.name)
        self.assertIn("Copper Lantern",frames[3][0]["opening"])
