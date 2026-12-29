"""Commands, stock conservation, local starts and first-read-only ability effects."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_dev90_chat as chat
from worldseed.entities.components import Vitals
from worldseed.sim.commands import IntroduceNPCCommand, LessonCommand, ReadBookCommand, RitualCommand
from worldseed.systems import (encounter, language, language_books, language_talk, mentoring,
                               personal_trade, reading, social_perks, talents, town_arrivals)
from worldseed.systems.state import BookState, LivingWorldState, MagicLaw, RitualState


class SocialTests(TestCase):
    setUp = chat.ChatTests.setUp
    ask = chat.ChatTests.ask

    def grant(self,skill,tag,n=1):
        # Isolate one ability without incidental bonuses from its prerequisites.
        bits = self.sim.state.player_talent_tree
        slot = talents.slots(skill)[tag]
        bits[skill] = bits.get(skill,0) | sum(1 << (slot+i*20) for i in range(n))

    def test_catalog_unique_and_independently_ranked(self):
        names = set()
        self.assertEqual(len(social_perks.TREES),15)
        for skill in social_perks.TREES:
            self.assertEqual(len(talents.slots(skill)),20)
            for node in talents.tree(skill)[:20]:
                self.assertNotIn(node.title,names)
                names.add(node.title)
                self.assertEqual(talents.power(self.sim.state,skill,node.tag),0)
                self.grant(skill,node.tag,12)
                self.assertEqual(talents.power(self.sim.state,skill,node.tag),12)

    def test_only_new_resident_learns_actual_landing_language(self):
        state = self.sim.state
        self.town.culture_id, self.other.culture_id = language.CODES[:2]
        for origin in ("capital","village","wilderness"):
            state.player_origin = origin
            state.player_languages = {language.TRADE:100}
            cell = SimpleNamespace(settlement_id=self.other.uid)
            with patch.object(self.sim.settlement_physicalization,"cell_at",return_value=cell):
                town_arrivals.learn_local_language(self.sim,self.sim.player_pos)
            self.assertEqual(language.level(state,self.other.culture_id),0 if origin=="wilderness" else 100)
            self.assertEqual(language.level(state,self.town.culture_id),0)
            state.player_languages[self.other.culture_id] = 42
            self.assertEqual(language.level(LivingWorldState.from_dict(state.to_dict()),self.other.culture_id),42)

    def test_meeting_perk_and_check_in_only_once(self):
        sim,npc = self.sim,self.target
        sim.state.introduced_npcs.remove(npc.uid)
        self.grant("conversation","welcome",3)
        self.grant("conversation","concern",2)
        sim.execute(IntroduceNPCCommand(1,npc.uid))
        rel = npc.relationships["player"]
        self.assertEqual(rel["trust"],4)
        sim.execute(IntroduceNPCCommand(1,npc.uid))
        self.assertEqual(rel["trust"],4)
        self.ask("well")
        self.assertEqual(rel["affection"],4)
        self.ask("well")
        self.assertEqual(rel["affection"],4)

    def test_daily_pivot_unlock_and_saved_attempts(self):
        self.sim.state.player_experience = 10000
        for tag in ("loss","suspicion","heat","fear"):
            self.grant("lying",tag)
        self.grant("lying","second",2)
        self.grant("manipulation","affection",3)
        with patch("worldseed.systems.skills.check",return_value=(16,0,True)):
            self.assertIn("vs",self.ask("bluff"))
            self.assertIn("vs",self.ask("flatter"))
        self.assertEqual(self.target.relationships["player"]["affection"],3)
        state = self.sim.state
        state.npcs[self.target.uid] = LivingWorldState.from_dict(state.to_dict()).npcs[self.target.uid]
        for q in ("bluff","flatter"):
            self.assertIn("already",self.ask(q))

    def test_directions_perk_needs_firsthand_knowledge_and_respects_heat(self):
        self.target.traits = ["suspicious"]
        self.target.knowledge.append(self.other.uid)
        self.target.relationships["player"] = {"trust":6}
        self.assertNotIn(self.other.name,self.ask("roads"))
        self.grant("conversation","directions",2)
        self.assertIn(self.other.name,self.ask("roads"))
        self.sim.state.player_crime_heat[self.town.uid] = 35
        self.assertNotIn(self.other.name,self.ask("roads"))

    def test_ritual_requires_actual_nearby_priest_in_the_room(self):
        from worldseed.systems import ritual_site
        self.target.occupation="priest"
        self.guard.occupation="priest"
        sim = self.sim
        self.assertEqual(ritual_site.context(sim,sim.player_pos),(False,3))
        plan=chat.ChatTests.inside(self)
        plan.function="shrine"
        self.assertEqual(ritual_site.context(sim,sim.player_pos),(True,2))
        sim.state.combat_recovery[self.target.uid] = sim.clock.minute+10
        self.assertEqual(ritual_site.context(sim,sim.player_pos),(True,1))

    def test_forced_surrender_and_coin_demand(self):
        self.grant("intimidation","bare",9)
        self.grant("intimidation","shop",2)
        self.assertIn("12 copper",self.ask("threat"))
        self.assertEqual(self.target.wealth+self.inv.count(chat.COIN),250)
        self.target.hp = 3
        with patch("worldseed.systems.assault_response.opponents",return_value={self.target.uid}):
            self.assertLess(encounter.parley_chance(self.sim,self.target),100)
            self.grant("persuasion","cease",3)
            self.assertEqual(encounter.parley_chance(self.sim,self.target),100)

    def test_seed_gift_and_spare_sale_unlock(self):
        npc,sim = self.target,self.sim
        npc.occupation = "hunter"
        self.inv.add("core:barley_seed",2)
        def seed(action):
            return next((row for row in personal_trade.offers(sim,npc,action)
                         if row.item=="core:barley_seed"),None)
        self.assertIsNone(seed("gift"))
        self.assertIsNone(seed("sell"))
        self.grant("appraisal","seed")
        self.grant("etiquette","seed")
        self.grant("etiquette","name",2)
        lot = seed("sell")
        self.assertIn("copper",self.ask("sell",lot.item,lot.price))
        self.assertIsNone(seed("sell"))
        self.ask("gift",seed("gift").item)
        self.assertEqual(npc.relationships["player"]["familiarity"],5)
        self.assertEqual(npc.inventory["core:barley_seed"],2)
        self.assertEqual(self.inv.count("core:barley_seed"),0)

    def test_trade_perks_requote_and_conserve_wealth(self):
        sim,npc = self.sim,self.target
        old, = personal_trade.offers(sim,npc,"buy")
        market = sim.player_trade_price("home",old.item,True)
        self.grant("haggling","merchant",5)
        self.grant("trading","one",5)
        before = deepcopy(sim.state.to_dict())
        new, = personal_trade.offers(sim,npc,"buy")
        self.assertLess(new.price,old.price)
        self.assertLess(sim.player_trade_price("home",old.item,True),market)
        self.assertIn("changed",self.ask("buy",old.item,old.price))
        self.assertEqual(before,sim.state.to_dict())
        self.ask("buy",new.item,new.price)
        self.assertEqual(self.inv.count(new.item),1)
        self.assertEqual(npc.wealth+self.inv.count(chat.COIN),250)

    def test_mentor_discount_applies_at_completion_once(self):
        sim,npc = self.sim,self.guard
        self.grant("scholarship","skill",3)
        self.grant("scholarship","trust",2)
        row = next(r for r in mentoring.lessons(sim,npc)[0] if r.key=="skill:melee")
        self.assertEqual(row.minutes,12)
        now = sim.clock.minute
        sim.execute(LessonCommand(1,npc.uid,row.key))
        self.assertEqual(sim.clock.minute,now+12)
        self.assertEqual(npc.relationships["player"]["trust"],2)
        self.assertFalse(mentoring.lessons(sim,npc)[0])

    def test_translation_is_observational_and_lesson_recall_is_earned(self):
        sim,npc = self.sim,self.guard
        code = npc.culture_id = language.CODES[2]
        npc.language_fluency = {code:100}
        self.grant("translation","Greetings")
        self.grant("linguistics","cup",2)
        word = language.categories()["Greetings"][0]
        self.assertEqual(language.translate(sim.state,code,word),word)
        self.assertNotIn(code,sim.state.player_vocabulary)
        with patch("worldseed.systems.language.chance",return_value=100):
            reply = language_talk.attempt(sim,npc,"language:cup")
        self.assertIn("2 extra words",reply)
        self.assertEqual(sim.state.player_vocabulary[code],["water","drink","cup"])

    def test_early_translation_and_first_reading_rewards(self):
        sim,state = self.sim,self.sim.state
        code = language.CODES[3]
        state.player_languages[code] = 48
        state.player_literacy = 33
        key="story:the_tenth_oar"
        row=reading.anthology()[key]
        book=BookState("book:1",row["title"],"Nell",key,1,"","player",code)
        state.books[book.uid] = book
        self.inv.add(reading.BOOK,1)
        cmd = ReadBookCommand(1,book_uid=book.uid)
        self.assertTrue(language_books.locked(state,book,row))
        self.grant("translation","access_story")
        self.assertFalse(language_books.locked(state,book,row))
        duration = reading.plan_read(sim,cmd)[1]
        self.grant("reading","speed_story",5)
        self.grant("reading","open_story")
        self.grant("reading","write_story",3)
        self.assertLess(reading.plan_read(sim,cmd)[1],duration)
        self.assertEqual(state.player_literacy,33)
        sim.execute(cmd)
        self.assertTrue(reading.has_read(state,book))
        sim.execute(cmd)
        self.assertEqual(state.player_literacy,36)

    def test_arcana_time_window_cost_and_ritual(self):
        from worldseed.ui.screens import magic_screen
        sim,state = self.sim,self.sim.state
        law = MagicLaw("magic:star:mend","star","mend","core:stone",10,2,time_constraint="night")
        state.magic_laws[law.uid] = law
        state.player_knowledge.append("knowledge:"+law.uid)
        v = sim.entities.get(1,Vitals)
        v.stamina,v.hp = 9,50
        self.assertFalse(sim.magic.cast(law.uid,v,sim.player_pos,17*60+50,self.inv)[1])
        self.grant("arcana","night")
        self.grant("arcana","mend")
        self.grant("arcana","hp",2)
        self.assertTrue(sim.magic.cast(law.uid,v,sim.player_pos,17*60+50,self.inv)[1])
        self.assertEqual((v.hp,v.stamina),(64,0))
        v.stamina = 100
        rite = RitualState("ritual:test","test","Hearth", [law.uid],{"core:stone":1},20,2,"shrine","hearth_ward")
        state.rituals[rite.uid]=rite
        self.grant("arcana","solo")
        self.grant("arcana","duration")
        snapshot=deepcopy(state.to_dict())
        text=magic_screen(sim)
        self.assertIn("15m; participants 1",text)
        self.assertIn("stamina=9",text)
        self.assertEqual(state.to_dict(),snapshot)
        sim.execute(RitualCommand(1,rite.uid))
        self.assertEqual(rite.performed_count,0)
        start=sim.clock.minute
        with patch("worldseed.systems.ritual_site._shrine",return_value=True):
            sim.execute(RitualCommand(1,rite.uid))
        self.assertEqual(rite.performed_count,1)
        self.assertEqual(sim.clock.minute,start+15)
        self.assertEqual(self.inv.count("core:stone"),1)
