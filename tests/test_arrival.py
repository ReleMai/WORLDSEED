"""Arrival stays on the display thread, outside simulation and save time."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Event, get_ident
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_save_failure_ui import RecoveryTerminal
from worldseed import app
from worldseed.persistence.database import WorldDatabase
from worldseed.ui import arrival, arrival_loading
from worldseed.ui.pointer import WindowCloseRequested


def terminal():
    term = RecoveryTerminal()
    term._animated_loading = True
    term._reduced_motion = False
    term.clock = Mock()
    return term


class LoadingTests(unittest.TestCase):
    def test_worker_database_survives_single_owner_handoff_and_reopen(self):
        owner = get_ident()
        term = terminal()
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'handoff.db'

            def create(selection, progress):
                self.assertNotEqual(owner, get_ident())
                db = WorldDatabase.create(path, "Test", "00"*32, handoff=progress.handoff)
                progress.database = db
                progress("done", 1.)
                return db

            def display(phase, value, detail):
                self.assertEqual(owner, get_ident())

            with patch.object(arrival_loading, 'poll'):
                db = arrival_loading.load(term, None, create, display)
                db.set_meta('turn', 9)
                db.connection.commit()
                db.close()

                def resume(selection, progress):
                    return WorldDatabase.open(path, handoff=progress.handoff)

                db = arrival_loading.load(term, None, resume, display)
                self.assertEqual(db.get_meta('turn'), 9)
                db.close()

    def test_app_close_waits_for_sqlite_then_checkpoints_only_new_character(self):
        owner = get_ident()
        for new in (True, False):
            with self.subTest(new=new), TemporaryDirectory() as folder:
                term = terminal()
                selection = app.StartSelection(Path(folder)/'load.db', new)
                ready, leaving = Event(), Event()
                ctx = SimpleNamespace()

                def prepare(sel, progress):
                    db = WorldDatabase.create(sel.path, "Test", "00"*32, handoff=progress.handoff)
                    progress.database = ctx.db = db
                    with db.connection:
                        db.set_meta('turn', 11)
                        ready.set()
                        self.assertTrue(leaving.wait(3))
                        db.set_meta('turn', 12)
                    return ctx

                def quit_during_load(term):
                    self.assertTrue(ready.wait(3))
                    leaving.set()
                    raise WindowCloseRequested()

                def checkpoint(live, *, backup):
                    self.assertEqual(owner, get_ident())
                    self.assertFalse(backup)
                    self.assertEqual(live.db.get_meta('turn'), 12)
                    with live.db.connection:
                        live.db.set_meta('turn', 13)

                with (patch.object(app, '_make_display_backend', return_value=term),
                      patch.object(app, '_choose_world', side_effect=[selection, None]),
                      patch.object(app, '_load_context', side_effect=prepare),
                      patch.object(arrival_loading, 'poll', side_effect=quit_during_load),
                      patch.object(app, '_save', side_effect=checkpoint),
                      patch.object(app, 'run_game') as run):
                    self.assertEqual(app.main(), 0)
                run.assert_not_called()
                term.restore.assert_called_once()
                with self.assertRaises(sqlite3.ProgrammingError):
                    ctx.db.get_meta('turn')
                db = WorldDatabase.open(selection.path)
                self.assertEqual(db.get_meta('turn'), 13 if new else 12)
                db.close()

    def test_new_game_intro_only_after_initial_checkpoint(self):
        term = terminal()
        messages = []
        db = Mock(path=Path('test.db'))
        ctx = app.GameContext(db, None, None, None, None, 1)
        choices = [app.StartSelection(db.path, new) for new in (True, False)]
        with (patch.object(app, '_make_display_backend', return_value=term),
              patch.object(app, '_choose_world', side_effect=choices),
              patch.object(app, '_load_context', return_value=ctx),
              patch.object(arrival_loading, 'poll', return_value=False),
              patch.object(arrival, 'play', side_effect=lambda *a: messages.append('story')),
              patch.object(app, '_save', side_effect=lambda *a, **kw: messages.append('save')),
              patch.object(app, 'run_game', side_effect=['menu', 'quit']) as run):
            self.assertEqual(app.main(), 0)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(messages, ['save', 'story'])


class ArrivalTests(unittest.TestCase):
    def test_reveal_and_lines_vary_without_exposing_game_data(self):
        cells = arrival_loading.mosaic()
        self.assertEqual(cells, arrival_loading.mosaic())
        self.assertEqual(len(set((i,j) for _,i,j,_ in cells)), 27*27)
        for new in (True, False):
            self.assertNotEqual(arrival_loading.message(new, 0, .35),
                                arrival_loading.message(new, 4, .35))
        self.assertEqual(arrival_loading.message(True, 20, 1), "The road is yours.")

    def test_camera_shakes_once_returns_to_normal_and_respects_motion(self):
        def view(t, still=False):
            return arrival.framing(t, still, 1280, 720, 82)
        self.assertEqual(view(0)[3], 255)
        self.assertGreater(view(0)[0], view(3)[0])
        self.assertNotEqual(view(.85)[1:3], (0.,0.))
        self.assertEqual(view(2)[1:], (0.,0.,0))
        self.assertEqual(view(8), (1.,0.,0.,0))
        self.assertEqual(view(.85, True), view(8))
        self.assertLessEqual(arrival.framing(0, False, 3840, 2160, 90, 4.)[0], 4.)

    def test_skipping_or_quitting_restores_the_camera(self):
        term = terminal()
        for event in (True, WindowCloseRequested()):
            with (patch.object(arrival, 'Shot') as shot,
                  patch.object(arrival, 'poll', side_effect=[False, False, event])):
                if event is True:
                    arrival.play(term, None)
                else:
                    with self.assertRaises(WindowCloseRequested):
                        arrival.play(term, None)
                shot.return_value.close.assert_called_once()
                shot.return_value.frame.assert_called_once()

    def test_scenario_specific_workshop_uses_recorded_trade(self):
        info = SimpleNamespace(household_notes={'occupation':'Blacksmith'})
        state = SimpleNamespace(player_origin='workshop', casing_intel={'shop':info})
        sim = SimpleNamespace(state=state, interiors=Mock())
        sim.interiors.current_plan.return_value = SimpleNamespace(building_id='shop')
        self.assertIn('blacksmith', arrival.story(sim)[0])
        self.assertEqual(info.household_notes, {'occupation':'Blacksmith'})
        self.assertEqual(len(set(arrival.STORIES.values())), 6)
        state.player_origin = 'potter'
        title, introduction, controls = arrival.story(sim)
        self.assertIn('cottage', title)
        self.assertIn('village tongue', introduction)
        self.assertIn('kiln', controls)
