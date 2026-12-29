"""Clock-driven study, one-time learning, and the suspended outdoor walking pump."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from tests.test_dev85_party import training_ground
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.sim.commands import ReadBookCommand, WaitCommand
from worldseed.systems import language, language_books, reading
from worldseed.systems.state import BookState, ContainerState, LivingWorldState, SettlementState


class TimedReadingTests(TestCase):
    def setUp(self):
        self.sim, self.walker, *_ = training_ground(self)
        self.state = self.sim.state
        self.state.player_crafting_discovery_enabled = True
        self.pack = self.sim.entities.get(1, Inventory)

    def bind(self, key, code=language.TRADE, owner="player"):
        uid = self.state.uid("book")
        book = BookState(uid, key, "Mira", key, 0, "", owner, code)
        self.state.books[uid] = book
        if owner == "player":
            self.pack.add(reading.BOOK, 1)
        return book

    def test_every_lesson_waits_for_the_final_word(self):
        s = self.state
        for key, code in (("story:the_tenth_oar", language.TRADE),
                          ("recipe:core:reclaim_plant_fiber", language.TRADE),
                          ("story:the_potter_s_thumb", language.TRADE),
                          ("knowledge:surveying", language.TRADE),
                          ("story:a_grammar_of_gifts", language.CODES[0])):
            with self.subTest(key=key):
                book = self.bind(key, code)
                s.player_languages[language.CODES[0]] = 25
                command = ReadBookCommand(1, book_uid=book.uid)
                start = self.sim.clock.minute
                def snapshot():
                    return deepcopy((s.player_read_texts, s.player_knowledge, s.player_languages,
                                     s.player_vocabulary, s.player_skills, s.player_discovered_recipes))
                before = snapshot()
                def progress(cmd, minutes, advance):
                    self.assertEqual(cmd, command)
                    self.assertGreater(minutes, 1)
                    self.assertEqual(before, snapshot())
                    advance(minutes - 1)
                    self.assertEqual(before, snapshot())
                    advance(1)
                    self.assertEqual(before, snapshot())
                self.sim._action_progress_callback = progress
                _, duration, _ = reading.plan_read(self.sim, command)
                self.assertIn("Fully read", self.sim.execute(command).reading_notice)
                self.assertEqual(self.sim.clock.minute, start + duration)
                self.assertTrue(reading.has_read(s, book))
                self.assertTrue(reading.label(s, book).startswith("Fully Read"))
                earned = snapshot(), s.player_experience
                self.sim.execute(command)
                self.assertEqual(earned, (snapshot(), s.player_experience))
                self.assertEqual(self.sim.clock.minute, start + duration)
        self.assertIn("core:reclaim_plant_fiber", s.player_discovered_recipes)
        self.assertIn("knowledge:surveying", s.player_knowledge)
        self.assertEqual(s.player_skills["crafting"], 1)
        self.assertIn("story:the_tenth_oar", {key for key, *_ in reading.read_stories(s)})
        row = reading.anthology()[book.knowledge]
        expected = language_books.exercise(s, book, row)[1].values()
        self.assertEqual(list(expected), s.player_vocabulary[code])
        self.assertGreater(s.player_languages[code], 25)
        self.assertGreaterEqual(s.player_experience, 110)
        restored = LivingWorldState.from_dict(s.to_dict())
        self.assertTrue(reading.has_read(restored, book))
        self.assertEqual(restored.player_vocabulary, s.player_vocabulary)

    def test_shelf_access_rechecked_without_reading_the_replacement(self):
        shelf = ContainerState("s", 9, 9, 0, "owner", 18000, 18000, {reading.BOOK:1})
        self.state.containers["indoor-storage:s"] = shelf
        book = self.bind("recipe:core:reclaim_plant_fiber", owner="container:s")
        def swap(cmd, minutes, advance):
            self.assertEqual(cmd.book_uid, book.uid)
            advance(minutes)
            book.owner = "elsewhere"
            self.bind("story:the_tenth_oar", owner="container:s")
        cmd = ReadBookCommand(1, "shelf")
        with patch.object(self.sim.interiors, "container_for_furniture", return_value=shelf), \
             patch.object(self.sim.interiors, "container_in_reach", return_value=True), \
             patch.object(self.sim.property_storage, "blocks_actor", return_value=False):
            self.sim._action_progress_callback = swap
            self.assertFalse(self.sim.execute(cmd).reading_notice)
            self.assertFalse(self.state.player_read_texts)
            self.assertFalse(self.state.player_discovered_recipes)
            self.sim._action_progress_callback = None
            self.assertIn("Fully read", self.sim.execute(cmd).reading_notice)
        self.assertEqual(self.state.player_read_texts, ["story:the_tenth_oar"])
        self.assertEqual(shelf.items, {reading.BOOK:1})

    def test_short_read_cannot_teach_and_translations_never_duplicate_rank(self):
        def interrupt(cmd, minutes, advance):
            advance(minutes - 1)
        self.sim._action_progress_callback = interrupt
        key = "story:the_potter_s_thumb"
        book = self.bind(key)
        cmd = ReadBookCommand(1,book_uid=book.uid)
        self.assertFalse(self.sim.execute(cmd).reading_notice)
        self.assertFalse(self.state.player_read_texts)
        self.sim._action_progress_callback = None
        self.sim.execute(cmd)
        code = language.CODES[0]
        translation = self.bind(key, code)
        self.assertFalse(reading.has_read(self.state, translation))
        translated = ReadBookCommand(1,book_uid=translation.uid)
        minute = self.sim.clock.minute
        self.assertFalse(self.sim.execute(translated).reading_notice)
        self.assertEqual(self.sim.clock.minute, minute)
        self.state.player_languages[code] = 50
        self.sim.execute(translated)
        self.assertTrue(reading.has_read(self.state, translation))
        self.assertTrue(self.state.player_vocabulary[code])
        self.assertEqual(self.state.player_skills["crafting"], 1)
        self.assertEqual(len(reading.read_stories(self.state)), 1)

    def test_long_wait_stays_hourly_when_the_presenter_splits_time(self):
        from worldseed.config import ACTIVE_TICK_REPLAY_LIMIT_MINUTES
        self.sim.set_free_movement_enabled()
        start = self.sim.clock.minute
        duration = ACTIVE_TICK_REPLAY_LIMIT_MINUTES + 1
        def split(cmd, minutes, advance):
            advance(minutes // 2)
            advance(minutes - minutes // 2)
        self.sim._action_progress_callback = split
        with patch.object(self.sim.npcs, 'tick_update') as tick, \
             patch('worldseed.systems.free_movement.advance_timed_walks') as walk:
            self.sim.execute(WaitCommand(1, duration))
        tick.assert_not_called()
        self.assertEqual(self.sim.clock.minute, start + duration)
        self.assertEqual([call.args[1] for call in walk.call_args_list],
                         list(range((start // 60 + 1) * 60, start + duration + 1, 60)))

    def test_walks_progress_during_actions_and_match_different_frame_splits(self):
        def walk(sim, walker, chunks):
            sim.set_free_movement_enabled()
            town = SettlementState("town", "Oakmead", 0, 0, 9, 9, 40, "", "", "")
            sim.state.settlements[town.uid] = town
            walker.settlement_id, walker.home_id = town.uid, "home"
            walker.tasks = [{"kind":"move", "x":18, "y":9, "z":0, "exact":True},
                            {"kind":"wait", "duration_minutes":10}]
            times = []
            def progress(cmd, minutes, advance):
                self.assertEqual(sum(chunks), minutes)
                for chunk in chunks:
                    advance(chunk)
                    times.append(walker.x + walker.fx)
                    self.assertIn(walker, sim.npcs.nearby_npcs(WorldPos(walker.x,walker.y,0), 0))
            sim._action_progress_callback = progress
            sim.execute(WaitCommand(1, 5))
            return times
        batched = walk(self.sim, self.walker, [5])
        other, walker, *_ = training_ground(self)
        split = walk(other, walker, [1, 1, 3])
        self.assertGreater(split[0], 10.5)
        self.assertGreater(split[1], split[0])
        self.assertAlmostEqual(split[-1], 18.5)
        self.assertEqual(batched[-1], split[-1])
        self.assertEqual(walker.tasks, self.walker.tasks)
        self.assertEqual(other.player_pos, WorldPos(9,9,0))
