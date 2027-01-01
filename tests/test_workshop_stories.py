"""Printed workshop examples and spoken care responses use the live game paths."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from tests import test_dev90_chat
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.sim.commands import ConverseCommand
from worldseed.systems import language, reading
from worldseed.systems.reading_manuals import guide
from worldseed.systems.state import BookState, LivingWorldState
from worldseed.systems.town_directions import script


class CareReplies(TestCase):
    def setUp(self):
        game = test_dev90_chat.ChatTests()
        self.addCleanup(game.doCleanups)
        game.setUp()
        self.sim, self.guard, self.trader = game.sim, game.guard, game.target
        for npc in (self.guard, self.trader):
            npc.relationships["player"] = {}
            npc.pain, npc.thirst, npc.rest, npc.hunger = 25, 65, 60, 70

    def ask(self, npc, topic):
        return self.sim.execute(ConverseCommand(1,npc.uid,"rapport:"+topic)).chat_reply

    def test_same_offer_different_speakers_then_a_follow_up_without_another_reward(self):
        voices = script()["voices"]["choices"]
        inventory = deepcopy(self.trader.inventory)
        guard = self.ask(self.guard,"company")
        trader = self.ask(self.trader,"company")
        self.assertIn(voices["guard"]["choices"]["company"]["text"], guard)
        self.assertIn(voices["merchant"]["choices"]["company"]["text"], trader)
        self.assertNotEqual(guard, trader)
        self.assertIn("Trust +3",trader)
        prior = deepcopy(self.trader.relationships)
        # The same social budget covers a different offer, but this is the
        # first time anyone has mentioned hunger to this particular person.
        first = self.ask(self.trader,"hungry")
        self.assertIn(voices["merchant"]["choices"]["hungry"]["text"],first)
        self.assertIn("No further change",first)
        self.sim.state.conversation_notes = LivingWorldState.from_dict(
            self.sim.state.to_dict()).conversation_notes
        repeated = self.ask(self.trader,"company")
        self.assertIn(voices["again"]["choices"]["company"]["text"],repeated)
        self.assertIn("again at",repeated)
        self.assertEqual(self.trader.relationships,prior)
        self.assertEqual(self.trader.inventory,inventory)
        self.sim.clock.minute += 180
        self.assertEqual(self.ask(self.trader,"company"),trader)

    def test_all_authored_needs_and_the_generic_fallback_respect_availability(self):
        voices = script()["voices"]["choices"]
        care = script()["care"]["choices"]
        for role in ("guard","merchant","baker","blacksmith","carpenter","weaver"):
            self.trader.occupation = role
            self.sim.clock.minute += 180
            for topic in care:
                with self.subTest(role=role,topic=topic):
                    text = voices[role]["choices"][topic]["text"]
                    follow_up = voices["again"]["choices"][topic]["text"]
                    self.assertTrue(text and follow_up)
                    self.assertIn(text,self.ask(self.trader,topic))
                    self.assertIn(follow_up,self.ask(self.trader,topic))
        self.sim.clock.minute += 180
        self.trader.occupation = "unemployed"
        self.trader.hunger = 0
        self.assertEqual(self.ask(self.trader,"hungry"),"That moment has passed.")
        self.trader.hunger = 80
        self.assertIn(care["hungry"]["text"],self.ask(self.trader,"hungry"))


class WorkshopOrders(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_order_vignettes_reach_the_printed_copy_and_use_live_amounts(self):
        sim = SimpleNamespace(registry=self.registry, state=LivingWorldState())
        orders = script()["orders"]["choices"]
        self.assertTrue(orders)
        for key, row in orders.items():
            with self.subTest(recipe=key):
                recipe = self.registry.recipes["core:" + key]
                book = BookState("test",recipe.name,"Scribe","recipe:"+recipe.id,0,"","player",language.TRADE)
                text = reading.passage(sim,book)
                worked = text.split("THE APPRENTICE'S ORDER",1)[1].split("[[leaf]]",1)[0]
                self.assertTrue(row["text"])
                self.assertIn(row["text"],worked)
                self.assertIn(f"{recipe.minutes} minutes before adjustments",worked)
                for item, n in recipe.outputs.items():
                    self.assertIn(f"{n} × {self.registry.items[item].name}",worked)

    def test_heat_treatments_stay_single_and_other_orders_scale_consumables_only(self):
        for key in ("core:craft_smelt_sorted_iron_fragments","core:craft_smelt_selected_copper_granules"):
            recipe = self.registry.recipes[key]
            text = guide(self.registry,recipe)
            self.assertIn("one batch at a time",text)
            self.assertIn(f"{recipe.minutes} minutes before adjustments",text)
        recipe = replace(self.registry.recipes["core:reclaim_plant_fiber"],
                         id="test:reclaim_plant_fiber",minutes=12,catalysts={"core:wood":1})
        text = guide(self.registry,recipe)
        self.assertIn("2 batches",text)
        self.assertIn("20 units of fiber source",text)
        self.assertIn("24 minutes before adjustments",text)
        self.assertIn("1 × Wood",text)
        self.assertNotIn("2 × Wood",text)
