"""Playable death rolls back to a living SQLite checkpoint, even mid-action."""
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tests.test_save_failure_ui import RecoveryTerminal
from worldseed import app
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.checkpoints import ReloadCheckpoint
from worldseed.sim.commands import RestCommand, WaitCommand
from worldseed.systems import progression


def context(case):
    sim, db = prepared_engine(case)
    return app.GameContext(db, sim.registry, sim.world, sim.entities, sim, sim.player_id)


def wound(ctx):
    ctx.entities.get(ctx.player_id, Vitals).hp = 1
    ctx.sim.state.player_wounds.append(dict(
        part="chest", type="cut", bleeding=12, severity=90, source="untreated wound"))


class CheckpointTests(unittest.TestCase):
    def test_bleeding_unwinds_timed_sleep_before_waking_or_more_frames(self):
        ctx = context(self)
        sim = ctx.sim
        sim._reload_on_death = True
        app._save(ctx, backup=False)
        wound(ctx)
        advanced = []

        def progress(command, minutes, advance):
            for step in (1, minutes - 1):
                advanced.append(step)
                advance(step)

        sim._action_progress_callback = progress
        with self.assertRaises(ReloadCheckpoint):
            sim.execute(RestCommand(sim.player_id, 30))
        self.assertEqual(advanced, [1])
        self.assertFalse(getattr(sim, "_sleep_count", 0))
        with self.assertRaises(ReloadCheckpoint):
            app._try_save(ctx, backup=False)
        self.assertGreater(ctx.db.load_component(ctx.player_id, "Vitals")["hp"], 1)
        self.assertFalse(ctx.db.load_sim_state()["player_wounds"])

    def test_realtime_fatal_wounds_skip_successors(self):
        ctx = context(self)
        ctx.sim._reload_on_death = True
        wound(ctx)
        with self.assertRaises(ReloadCheckpoint):
            ctx.sim.advance_realtime(3)
        self.assertEqual(ctx.entities.get(ctx.player_id, Vitals).hp, 0)
        self.assertEqual(ctx.entities.get(ctx.player_id, Inventory).count("core:wood"), 3)

    def test_sleep_level_and_first_visit_save_before_another_command(self):
        ctx = context(self)
        sim = ctx.sim
        writes = []

        def save(live, *, backup=True):
            writes.append((backup, live.sim.clock.minute, progression.summary(sim.state).level,
                           tuple(sim.state.visited_settlements)))

        def nested_actions():
            sim.execute(RestCommand(sim.player_id, 30))
            self.assertEqual(len(writes), 1)
            self.assertIn("You rest", sim.log[-1].message)
            progression.award(sim, 100)
            sim.execute(WaitCommand(sim.player_id, 5))
            self.assertEqual(len(writes), 2)
            sim.state.visited_settlements.append("village")
            sim.execute(WaitCommand(sim.player_id, 5))
            self.assertEqual(len(writes), 3)
            sim.execute(WaitCommand(sim.player_id, 5))
            self.assertEqual(len(writes), 3)
            return "UI_REDRAW"

        term = RecoveryTerminal([nested_actions, "UI_REDRAW", "QUIT"])
        start = sim.clock.minute
        with patch.object(sim, "_post_action"), patch.object(app, "_present_game_frame"), \
             patch.object(app, "_save", side_effect=save):
            self.assertEqual(app.run_game(ctx, term), "quit")
        self.assertEqual(writes, [
            (False, start + 30, 1, ()), (False, start + 35, 2, ()),
            (False, start + 40, 2, ("village",)), (True, start + 45, 2, ("village",))])
        self.assertIsNone(sim._checkpoint_after_action)

    def test_first_input_death_reopens_real_checkpoint_without_offline_time(self):
        original = context(self)
        start = app.StartSelection(original.db.path, True)
        frames = []
        reopened = []
        open_world = app._open_world

        def reload(selection, progress, prepare_world, *, reloading):
            reopened.append((selection.path, selection.is_new, reloading))
            # Use the small prepared fixture instead of regional generation.
            with patch.object(app.Simulation, "_ensure_nearby_world"), \
                 patch.object(app.Simulation, "_discover"):
                return open_world(selection, progress, False, reloading=reloading)

        def frame(term, ctx, renderer, *args):
            frames.append((ctx.sim.clock.minute, ctx.entities.get(ctx.player_id, Vitals).hp,
                           ctx.entities.get(ctx.player_id, Inventory).count("core:wood"),
                           ctx.sim.log[-1].message if ctx.sim.log else ""))

        def fatal_input():
            wound(original)
            original.entities.get(original.player_id, Inventory).remove("core:wood", 2)
            original.sim.execute(WaitCommand(original.player_id, 1))
            self.fail("The lethal wait should not return")

        term = RecoveryTerminal([fatal_input, "QUIT"])
        with patch.object(app, "_choose_world", side_effect=[start, None]), \
             patch.object(app, "_make_display_backend", return_value=term), \
             patch.object(app, "_load_context", return_value=original), \
             patch.object(app, "_open_world", side_effect=reload), \
             patch.object(app, "_present_game_frame", side_effect=frame), \
             patch.object(app, "_view_text") as errors:
            self.assertEqual(app.main(), 0)
        errors.assert_not_called()
        self.assertEqual(reopened, [(start.path, False, True)])
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0][:3], frames[1][:3])
        self.assertIn("Reloaded your last save", frames[1][3])


if __name__ == "__main__":
    unittest.main()
