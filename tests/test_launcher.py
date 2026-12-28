"""Offline launcher, exact Continue target and build feed boundaries."""
from __future__ import annotations

from hashlib import sha256
from concurrent.futures import CancelledError
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import sys
import unittest
from unittest.mock import patch
import zipfile

import pygame as pg
import run_launcher as launcher
import run_worldseed_gpu as game
from worldseed.core.coords import WorldPos
from worldseed.persistence.database import WorldDatabase
from worldseed.ui import launcher_updates as updates, startup
from worldseed.ui.launcher_view import LauncherView, SIZE, page_notes
from worldseed.ui.save_catalog import list_saves

OLD = '1' * 40
NEW = '2' * 40
RUN = dict(event='push', head_branch='main', head_sha=NEW, conclusion='success',
           head_commit={'message': 'New landscape'}, id=19)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root / 'saves'
        pg.font.init()
        self.addCleanup(launcher.font.cache_clear)

    def state(self):
        with patch.object(launcher, 'RUNTIME', self.root), patch.object(launcher, 'installed_commit', return_value=OLD):
            return launcher.Launcher()

    def save(self, name, timestamp):
        path = self.directory / name
        db = WorldDatabase.create(path, 'Moss Creek', b'seed'.hex())
        try:
            db.save_state(turn=2, tile_deltas={}, player_id=1, position=WorldPos(2,3,0),
                          inventory={}, sim_state={'player_name': 'Mira', 'clock_minute': 3100})
            db.set_meta('last_saved_at', timestamp)
            db.connection.commit()
        finally:
            db.close()
        return path

    def test_offline_play_empty_folder_and_paged_notes(self):
        with patch.object(updates, '_get', side_effect=AssertionError('network during launch')):
            state = self.state()
            self.assertFalse(state.enabled('continue'))
            self.assertFalse(self.directory.exists())
            canvas = LauncherView().render(state)
            self.assertEqual(canvas.get_size(), SIZE)
            state.activate('next')
            self.assertEqual(state.page, 1)
            state.activate('previous')
            state.activate('previous')
            self.assertEqual(state.page, 0)
            self.assertGreater(len(page_notes([('long', 'word ' * 550)])), 3)
            with patch.object(launcher, 'start_game') as start:
                state.activate('continue')
                start.assert_not_called()
                state.activate('play')
                start.assert_called_once_with(None)

    def test_continue_filters_partial_newer_and_damaged_without_writes_or_path_injection(self):
        chosen = self.save('-A #1.db', 100)
        self.save('Old.db', 50)
        (self.directory / 'Corrupt.db').write_bytes(b'broken')
        WorldDatabase.create(self.directory / 'Incomplete.db', 'New', '00').close()
        future = self.save('Future.db', 300)
        db = WorldDatabase.open(future)
        db.set_meta('save_schema', 100)
        db.connection.commit()
        db.close()
        snapshot = {p: p.read_bytes() for p in self.directory.iterdir()}
        state = self.state()
        self.assertEqual((state.save.path, state.save.player_name, state.save.day), (chosen, 'Mira', 3))
        self.assertEqual(sum(s.resumable for s in list_saves(self.directory)), 2)
        self.assertTrue(next(s for s in list_saves(self.directory) if not s.checkpoint).valid)
        with patch.object(startup, 'DEFAULT_SAVE_DIR', self.directory):
            self.assertIsNone(startup.resume_selection('../-A #1.db'))
            self.assertIsNone(startup.resume_selection('Future.db'))
            self.assertEqual(startup.resume_selection(chosen.name).path, chosen)
        self.assertEqual(snapshot, {p: p.read_bytes() for p in self.directory.iterdir()})
        with patch.object(launcher, 'FROZEN', True), patch.object(launcher.subprocess, 'Popen') as spawn:
            state.activate('continue')
            command, = spawn.call_args.args
            self.assertEqual(Path(command[0]).name, 'WORLDSEED_GPU.exe')
            self.assertEqual(command[1:], ['--continue-save=' + chosen.name])
            self.assertEqual(spawn.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1')
        with patch('worldseed.app.main', return_value=0) as main:
            self.assertEqual(game.main(command[1:]), 0)
            main.assert_called_once_with(continue_save=chosen.name)

    def test_return_to_menu_does_not_continue_twice(self):
        from worldseed import app
        path = self.save('Once.db', 10)
        with patch.object(startup, 'DEFAULT_SAVE_DIR', self.directory), patch.object(app, '_make_display_backend') as backend, \
                patch.object(app, '_load_context', side_effect=ValueError('load failed')) as load, \
                patch.object(app, '_view_text'), patch.object(app, 'write_crash_report'), \
                patch.object(app, '_choose_world', return_value=None) as menu:
            backend.return_value.size.return_value = (96, 32)
            self.assertEqual(app.main(continue_save=path.name), 0)
            menu.assert_called_once()
            load.assert_called_once()

    def test_offline_fetch_does_not_disable_play(self):
        state = self.state()
        with patch.object(updates, '_get', side_effect=TimeoutError):
            state._fetch(None)
            self.assertTrue(state.tick())
        self.assertIn('Offline', state.status)
        self.assertTrue(state.enabled('play'))
        self.assertTrue(state.enabled('update'))

    def test_feed_filters_non_main_mismatched_expired_and_older_builds(self):
        feed = {'workflow_runs': [{**RUN, 'head_branch': 'topic'}, RUN]}
        valid = dict(name='WORLDSEED-Windows-GPU-CANDIDATE-' + NEW, expired=False,
                     id=31, size_in_bytes=1000, digest='sha256:' + '0'*64)
        with patch.object(updates, '_get', side_effect=[feed, {'status':'behind'}]):
            self.assertIsNone(updates.fetch_updates(OLD)[2])
        with patch.object(updates, '_get', return_value=feed):
            self.assertIsNone(updates.fetch_updates(NEW)[2])
        artifacts = [{**valid, 'expired':True}, {**valid, 'name':'source'}]
        with patch.object(updates, '_get', side_effect=[feed, {'status':'ahead'}, {'artifacts':artifacts}]):
            self.assertIsNone(updates.fetch_updates(OLD)[2])
        with patch.object(updates, '_get', side_effect=[feed, {'status':'ahead'}, {'artifacts':[valid]}]):
            notes, _, item = updates.fetch_updates(OLD)
            self.assertEqual(len(notes), 1)
            self.assertEqual(item.link, 'https://github.com/ReleMai/WORLDSEED/actions/runs/19/artifacts/31')

    def test_verified_download_requires_both_hash_and_exact_build(self):
        archive = self.root / 'download.zip'
        with zipfile.ZipFile(archive, 'w') as bundle:
            bundle.writestr('GPU_BUILD.json', json.dumps({'commit': NEW}))
            bundle.writestr('WORLDSEED_GPU.exe', b'MZ')
            bundle.writestr('WORLDSEED Launcher.exe', b'MZ')
        digest = sha256(archive.read_bytes()).hexdigest()
        size = archive.stat().st_size
        updates.verify_archive(archive, updates.Download(NEW, 1, 2, digest, size))
        for commit, checksum in [(NEW, '0'*64), (OLD, digest)]:
            with self.assertRaises(ValueError):
                updates.verify_archive(archive, updates.Download(commit, 1, 2, checksum, size))

    def test_progress_and_cancel_restore_play_and_allow_retry(self):
        state = self.state()
        state.update = updates.Download(NEW, 1, 2, '0'*64, 10_000_000)
        with patch.object(launcher, 'Thread'):
            state.activate('update')
            self.assertTrue(state.enabled('update'))
            self.assertFalse(state.enabled('play'))
            state.results.put(('progress', 2_500_000))
            state.tick()
            self.assertIn('25%', state.status)
            state.activate('update')
            self.assertTrue(state.cancel.is_set())
            with patch.object(launcher, 'download', side_effect=CancelledError):
                state._fetch(state.update)
            state.tick()
            self.assertIn('cancelled', state.status)
            self.assertTrue(state.enabled('play'))
            state.activate('update')
            self.assertFalse(state.cancel.is_set())
            self.assertEqual(state.update_label, 'Cancel download')

    def test_stop_partial_download_and_reap_writer(self):
        cancel = Event()
        target = self.root / 'partial'
        command = [sys.executable, '-u', '-c', "import time; print('partial'); time.sleep(10)"]
        with self.assertRaises(CancelledError):
            updates._transfer(command, target, 1024, lambda count: cancel.set(), cancel)
        self.assertEqual(target.read_bytes().strip(), b'partial')
        target.unlink()

    def test_idle_deadline_resets_while_data_arrives(self):
        target = self.root / 'partial'
        with patch.object(updates, 'time') as clock, patch.object(updates.subprocess, 'Popen') as process:
            proc = process.return_value.__enter__.return_value
            proc.returncode = 0
            def poll():
                if target.stat().st_size == 12:
                    return 0
                with target.open('ab') as out:
                    out.write(b'x')
            proc.poll.side_effect = poll
            clock.monotonic.side_effect = range(0, 780, 60)
            self.assertTrue(updates._transfer([], target, 12, None, None))
            proc.kill.assert_not_called()
            proc.poll.side_effect = None
            proc.poll.return_value = None
            clock.monotonic.side_effect = [0., 91.]
            with self.assertRaises(TimeoutError):
                updates._transfer([], target, 12, None, None)
            proc.kill.assert_called_once()
