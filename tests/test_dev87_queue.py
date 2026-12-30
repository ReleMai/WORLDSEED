"""Mixed work on the actual simulation clock and retained workbench."""
from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory, Vitals
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import CraftCommand, QuickSalvageCommand, WorkQueueCommand
from worldseed.systems.state import LivingWorldState
from worldseed.systems.work_queue import MAX_UNITS, units
from worldseed.ui.live_panels import LivePanels
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.work_queue import handle

RING = "core:bone_ring"
HINGE = "core:bent_door_hinge"


class WorkQueueTests(unittest.TestCase):
    def setUp(self):
        sim, self.db = prepared_engine(self)
        self.sim = sim
        sim._ensure_nearby_world = lambda *args, **kwargs: None
        self.inv = sim.entities.get(1, Inventory)
        self.vitals = sim.entities.get(1, Vitals)
        self.inv.add("core:bone", 8)
        self.inv.add("core:stone_knife", 1)
        self.sim.state.player_readied_weapon = "core:stone_knife"
        self.inv.add(HINGE, 4)
        sim.state.player_crafting_discovery_enabled = True
        sim.state.player_discovered_recipes = [RING]
        self.queue = sim.state.player_work_queue
        self.term = SimpleNamespace()

    def add(self, item=RING, count=1):
        kind = "salvage" if item == HINGE else "craft"
        return self.sim.execute(WorkQueueCommand(1, "add", kind, item, count)).queue_notice

    def run_jobs(self):
        return handle(self.sim, self.term, None, "UI_ACTION:queue:run", RING)

    def test_ordered_mixed_work_matches_direct_commands_and_clock(self):
        sim = self.sim
        start = sim.clock.minute
        inventory = dict(self.inv.items)
        self.add(count=2)
        self.add(HINGE)
        self.add(HINGE)
        self.assertEqual((self.inv.items, sim.turn, sim.clock.minute), (inventory, 0, start))
        actions = []
        def progress(action, duration, advance):
            actions.append((action, duration))
            advance(duration)
        sim._action_progress_callback = progress
        self.assertEqual(self.run_jobs(), "Queue complete.")
        self.assertEqual([a for a, _ in actions], [CraftCommand(1, RING)] * 2 +
                         [QuickSalvageCommand(1, HINGE)] * 2)
        self.assertEqual(sim.clock.minute, start + sum(duration for _, duration in actions))
        self.assertEqual((sim.turn, self.inv.count(RING), self.inv.count(HINGE)), (4, 2, 2))
        self.assertEqual((len(sim.state.player_salvage_log), self.queue), (2, []))

    def test_damage_pauses_after_exactly_one_and_resume_does_not_duplicate(self):
        self.add(count=3)
        def hurt(action, duration, advance):
            advance(duration)
            self.vitals.hp -= 2
        self.sim._action_progress_callback = hurt
        self.assertIn("damage", self.run_jobs())
        self.assertEqual((self.inv.count(RING), units(self.queue)), (1, 2))
        self.sim._action_progress_callback = None
        self.run_jobs()
        self.assertEqual((self.sim.turn, self.inv.count(RING), self.inv.count("core:bone")), (3, 3, 5))

    def test_warnings_require_acknowledgement_at_start_and_new_threshold(self):
        self.add(count=2)
        self.vitals.hunger = 84
        self.assertIn("Food 16%", self.run_jobs())
        self.assertEqual(self.sim.turn, 0)
        def thirsty(action, duration, advance):
            advance(duration)
            self.vitals.thirst = 81
        self.sim._action_progress_callback = thirsty
        self.assertIn("Water 19%", self.run_jobs())
        self.assertEqual(units(self.queue), 1)
        self.vitals.thirst = 95
        self.assertIn("Danger", self.run_jobs())
        self.assertEqual(units(self.queue), 1)
        self.assertIn("complete", self.run_jobs())
        self.assertFalse(self.queue)

    def test_stale_orders_recheck_tools_inventory_equipment_and_threat(self):
        self.add(count=2)
        self.add(HINGE)
        self.inv.remove("core:stone_knife", 1)
        self.assertIn("cut", self.run_jobs())
        self.inv.add("core:stone_knife", 1)
        self.sim.state.player_readied_weapon = "core:stone_knife"
        self.inv.remove("core:bone", 7)
        with patch.object(self.sim, "combat_active", return_value=True):
            self.assertIn("threat", self.run_jobs())
        self.assertEqual(self.sim.turn, 0)
        self.assertIn("Paused", self.run_jobs())
        self.assertEqual((self.sim.turn, units(self.queue)), (1, 2))
        self.sim.execute(WorkQueueCommand(1, "remove", index=0))
        self.sim.state.player_equipment["hand"] = HINGE
        self.assertIn("Unequip", self.run_jobs())
        self.assertEqual((self.inv.count(HINGE), self.sim.turn, units(self.queue)), (4, 1, 1))

    def test_pending_only_sqlite_roundtrip_legacy_and_verifier_bounds(self):
        self.add(count=3)
        self.sim.execute(WorkQueueCommand(1, "step"))
        raw = self.sim.state.to_dict()
        self.db.save_state(turn=self.sim.turn, tile_deltas={}, player_id=1, position=self.sim.player_pos,
                           inventory=self.inv.items, sim_state=raw)
        self.assertFalse(self.db.verify())
        loaded = LivingWorldState.from_dict(self.db.load_sim_state())
        self.assertEqual(loaded.player_work_queue, self.queue)
        self.assertEqual(units(loaded.player_work_queue), 2)
        raw["player_work_queue"][0]["count"] = True
        self.assertIn("invalid player work queue", validate_sim_state(raw))
        with self.assertRaises(ValueError):
            LivingWorldState.from_dict(raw)
        del raw["player_work_queue"]
        self.assertFalse(LivingWorldState.from_dict(raw).player_work_queue)
        self.assertEqual(units(self.queue), 2)
        self.sim.execute(WorkQueueCommand(1, "remove", index=0))
        self.sim.execute(WorkQueueCommand(2, "add", "craft", RING, 1))
        self.assertFalse(self.queue)
        for _ in range(MAX_UNITS // 10):
            self.add(count=10)
        self.assertIn("limit", self.add())
        self.assertEqual(units(self.queue), MAX_UNITS)

    @unittest.skipUnless(PygameTerminal.available(), "pygame-ce required")
    def test_regular_menu_keeps_its_title_and_timer_inside_bounds(self):
        from worldseed.sim.commands import WaitCommand
        from worldseed.ui import menu_timer
        from worldseed.ui.widgets import MenuRow
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            term = PygameTerminal(800, 560)
            term.enter()
            self.addCleanup(term.restore)
            term._live_panels = LivePanels(term, None, None, SimpleNamespace(effective_paused=True))
            term.present_menu("Rest", [MenuRow("wait", "Wait ten minutes")], 0)
            panel = term._live_bounds.copy()
            title = panel.copy()
            title.height = 56
            def heading():
                return term.pg.image.tobytes(term.screen.subsurface(title), "RGB")
            before = heading()
            paint = menu_timer.draw
            seen = []
            def timer(owner, box, *args):
                self.assertEqual(heading(), before)
                self.assertTrue(panel.contains(box))
                seen.append(box)
                return paint(owner, box, *args)
            def redraw():
                term.screen.fill((23, 18, 22))
            ticks = []
            with patch("worldseed.ui.action_progress.visual_duration", return_value=.04), \
                    patch.object(menu_timer, "draw", side_effect=timer):
                term.present_timed_action(WaitCommand(1), 10, ticks.append, redraw)
            self.assertTrue(seen)
            self.assertEqual((sum(ticks), heading()), (10, before))

    @unittest.skipUnless(PygameTerminal.available(), "pygame-ce required")
    def test_retained_buttons_jobs_back_escape_pause_and_resume(self):
        from worldseed import app
        from worldseed.ui import menu_timer
        with patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"):
            term = PygameTerminal(960, 720)
            term.enter()
            self.addCleanup(term.restore)
            sim = self.sim
            ctx = SimpleNamespace(sim=sim, entities=sim.entities, registry=sim.registry, player_id=1)
            def redraw():
                term.screen.fill((12, 12, 12))
            term._live_panels = LivePanels(term, lambda: self.fail("Mid-job autosave path"), None,
                                           SimpleNamespace(effective_paused=True))
            keys = iter(["+", "UI_ACTION:queue:add", "k", "ESC", "UI_ACTION:queue:run",
                         "UI_ACTION:queue:run", "ESC"])
            def read_key():
                key = next(keys)
                if key.startswith("UI_ACTION:"):
                    self.assertTrue(any(token == key and term._hit_token(rect.center) == key
                                        for rect, token in term._pointer_targets), key)
                if key.endswith(":run"):
                    self.assertEqual(term._current_presentation, "crafting_unified")
                    if sim.turn == 0:
                        term.pg.event.post(term.pg.event.Event(term.pg.KEYDOWN, key=term.pg.K_ESCAPE))
                    else:
                        self.assertEqual((sim.turn, units(self.queue)), (1, 2))
                        self.assertEqual(self.inv.count(RING), 0)
                        self.assertIn(RING, self.inv.projects)
                return key
            term.read_key = read_key
            sim._action_progress_callback = lambda command, minutes, advance: term.present_timed_action(
                command, minutes, advance, redraw)
            with patch("worldseed.ui.action_progress.visual_duration", return_value=.04), \
                    patch.object(menu_timer, "draw", wraps=menu_timer.draw) as draw, \
                    patch.object(term, "_draw_action_progress", side_effect=AssertionError("actor timer")):
                app._crafting_menu_graphical(ctx, term)
            self.assertGreaterEqual(draw.call_count, 2)
            self.assertTrue(all(term._live_bounds.contains(call.args[1]) for call in draw.call_args_list))
            self.assertEqual((sim.turn, units(self.queue), self.inv.count(RING)), (3, 0, 2))
            self.assertFalse(self.inv.projects)
            self.assertEqual(term._input_mode, "ui")
