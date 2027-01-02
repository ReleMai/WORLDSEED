"""World-driven player moods and speech around a working bar."""
from unittest import TestCase
from unittest.mock import patch

from tests import test_taverns as inn
from worldseed.entities.components import Vitals
from worldseed.sim.commands import EatCommand
from worldseed.systems import listening, moodlets, surroundings, tavern_rounds, town_talk
from worldseed.systems.interior_state import InteriorActor, InteriorFurniture, InteriorRect
from worldseed.systems.state import LivingWorldState
from worldseed.ui.portrait_rail import ART, ICONS


class CompanyTests(TestCase):
    def setUp(self):
        inn.TavernTests.setUp(self)
        self.state = self.sim.state
        self.v = self.sim.entities.get(1,Vitals)
        hall = self.ground.rooms[0].rect
        self.x,self.y = hall.x+hall.w//2,hall.y+hall.h//2
        self.furniture("tavern_counter")
        self.furniture("dice_table",-1350)
        for who,dx in [("player",0),(self.target.uid,1500),(self.guard.uid,-1700)]:
            self.sim.interiors._put_actor(who,InteriorActor(self.ground.uid,self.x+dx,self.y))

    def furniture(self,name,dx=450):
        self.ground.furniture.append(InteriorFurniture(
            name,"core:"+name+"_piece",self.x+dx,self.y-320,810,640))

    def titles(self,minute=480):
        return {m.title for m in moodlets.active(self.state,self.v,minute)}

    def test_zone_hour_wall_temperature_and_art(self):
        before = self.state.to_dict()
        self.assertTrue({"At the bar","Among friends","Feeling lucky"}<=self.titles())
        self.assertNotIn("Evening revelry",self.titles())
        self.assertIn("Evening revelry",self.titles(1120))
        self.assertEqual(before,self.state.to_dict())
        for sprite in ICONS.values():
            self.assertTrue((ART/"sprites/items"/(sprite+".png")).is_file(),sprite)
        self.ground.walls.append(InteriorRect(self.x+300,self.y-500,50,950))
        self.assertNotIn("At the bar",self.titles())
        self.ground.walls.clear()
        self.furniture("woven_rug")
        self.furniture("hearth_rug")
        self.v.body_temp = 28
        self.assertNotIn("Thawing out",self.titles())
        self.furniture("house_hearth")
        self.assertIn("Thawing out",self.titles())
        self.v.body_temp = 74
        self.assertIn("Stifling heat",self.titles())
        self.ground.floor_index=1
        self.assertNotIn("Among friends",self.titles())
        self.furniture("single_bed")
        self.v.stamina=20
        self.assertIn("Ready to turn in",self.titles())

    def test_other_workplace_proximity_is_local(self):
        self.ground.function="clinic"
        self.furniture("hospital_bed")
        self.v.hp=43
        self.assertIn("Help at hand",self.titles())
        self.ground.function="pottery"
        self.furniture("pottery_wheel")
        self.assertIn("Steady rhythm",self.titles())
        self.state.interior_actors["player"].x += 5200
        self.assertNotIn("Steady rhythm",self.titles())
        self.sim.interiors._remove_actor("player")
        self.assertIsNone(surroundings.around(self.state,self.v,480))

    def test_drink_requires_consumption_in_taproom_and_expires_on_clock(self):
        ale = "core:small_ale"
        self.sim.execute(EatCommand(1,ale))
        self.assertNotIn("toast",self.state.mood_until)
        self.inv.add(ale,1)
        self.sim.execute(EatCommand(1,ale))
        self.assertEqual(self.inv.count(ale),0)
        end=self.state.mood_until["toast"]
        self.assertIn("A little merry",self.titles(end-1))
        self.assertNotIn("A little merry",self.titles(end))
        self.assertEqual(LivingWorldState.from_dict(self.state.to_dict()).mood_until,self.state.mood_until)
        self.state.mood_until.clear()
        self.ground.floor_index=1
        self.inv.add(ale,1)
        self.sim.execute(EatCommand(1,ale))
        self.assertNotIn("toast",self.state.mood_until)

    def test_hear_gossip_across_bar_and_refills_without_wall_leak(self):
        self.guard.hunger = 69
        def sample(minute):
            self.sim.clock.minute=self.state.clock_minute=minute
            self.sim.heard_speech=()
            listening.sample(self.sim)
        sample(488)
        self.assertIn(self.guard.name,self.sim.heard_speech[-1].text)
        self.assertIn("In the know",self.titles(488))
        self.state.mood_until.clear()
        sample(592)
        self.assertIn("refill",self.sim.heard_speech[-1].text)
        self.assertNotIn("gossip",self.state.mood_until)
        with patch("worldseed.systems.language.level",return_value=30):
            sample(488)
        self.assertNotIn("gossip",self.state.mood_until)
        self.ground.walls.append(InteriorRect(self.x+300,self.y-500,50,950))
        sample(488)
        self.assertNotIn("gossip",self.state.mood_until)
        self.assertFalse(self.sim.heard_speech)

    def test_supper_and_keeper_answers_preserve_roles_and_stock(self):
        npc=self.guard
        npc.hunger,npc.wealth=80,40
        self.town.prices["core:bread"]=4
        def coins():
            return npc.wealth+self.town.wealth+self.target.wealth
        before=coins()
        self.assertTrue(tavern_rounds._supper(self.sim,npc,self.target,self.town,self.ground,480))
        self.assertEqual(before,coins())
        self.assertEqual(self.store.items["core:bread"],3)
        self.assertLess(npc.hunger,80)
        for i in range(4):
            q=town_talk.exchange(self.sim,self.target,npc,i)
            a=town_talk.exchange(self.sim,npc,self.target,i)
            self.assertEqual((q.question,q.reply),(a.reply,a.question))
