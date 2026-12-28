"""Offline launcher, exact Continue target and build feed boundaries."""
from __future__ import annotations

from hashlib import sha256
from concurrent.futures import CancelledError
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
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

    def test_signed_release_checks_expiry_tampering_channel_and_rollback(self):
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        now = int(time.time())
        self.directory.mkdir()
        source = self.root / 'Channel'
        source.mkdir()
        def check(*, tamper=False, **kwargs):
            data = dict(version=updates.INSTALLED+1, notes='Mountain pass', channel=updates.CHANNEL,
                        commit=NEW, size=1024, sha256='a'*64, issued=now-60, expires=now+3600)
            data.update(kwargs)
            signature = key.sign(updates.signed_bytes(data)).hex()
            if tamper:
                data['size'] += 1
            (source / 'windows.json').write_text(json.dumps(dict(release=data, signature=signature)))
            return updates.fetch_updates(OLD, self.root, self.root)
        with self.assertRaises(updates.ReleaseError):
            check()
        with patch.object(updates, 'PUBLIC_KEY', public):
            self.assertIsNone(check(version=updates.INSTALLED, commit=OLD)[2])
            for changes in (dict(channel='other'), dict(expires=now), dict(issued=now+500),
                            dict(version=updates.INSTALLED-1), dict(tamper=True), dict(size=2_000_000_001)):
                with self.subTest(changes=changes), self.assertRaises(updates.ReleaseError):
                    check(**changes)
            notes, _, item = check()
            self.assertEqual(notes[0][1], 'Mountain pass')
            self.assertEqual(item.size, 1024)
            with self.assertRaises(updates.ReleaseError):
                check(version=updates.INSTALLED, commit=OLD)
            with self.assertRaises(updates.ReleaseError):
                check(sha256='b'*64)
        for base in ('http://insecure.org', 'https://a@b.com', 'https://a.b/path?token=secret',
                     'https://a.b/../', 'https://a.b/#fragment'):
            with self.assertRaises(ValueError):
                updates.https_base(base)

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

    def test_signed_transfer_is_atomic_cancellable_and_size_bounded(self):
        cancel = Event()
        source = self.root / 'Channel'
        source.mkdir()
        target = self.root / 'Updates'
        version = updates.INSTALLED + 1
        archive = source / f'WORLDSEED-Windows-{version}.zip'
        with zipfile.ZipFile(archive, 'w') as bundle:
            bundle.writestr('GPU_BUILD.json', json.dumps({'commit': NEW}))
            bundle.writestr('WORLDSEED_GPU.exe', b'MZ')
            bundle.writestr('WORLDSEED Launcher.exe', b'MZ')
        data = archive.read_bytes()
        item = updates.Download(NEW, version, int(time.time())+300, sha256(data).hexdigest(), len(data), source)
        with self.assertRaises(CancelledError):
            updates.download(item, target, progress=lambda _:cancel.set(), cancel=cancel)
        for broken in (data[:-1], data+b'x', b'X'+data[1:]):
            archive.write_bytes(broken)
            with self.assertRaises(updates.ReleaseError):
                updates.download(item, target)
            self.assertEqual(list(target.iterdir()), [])
        archive.write_bytes(data)
        self.assertEqual(updates.download(item, target).read_bytes(), data)

    def test_https_timeout_and_redirect_never_fall_back(self):
        for status in (301, 401, 500, 200):
            with patch.object(updates, 'HTTPSConnection') as client:
                response = client.return_value.getresponse.return_value.__enter__.return_value
                response.status = status
                response.read.side_effect = TimeoutError
                with self.assertRaises(TimeoutError if status == 200 else OSError):
                    with updates._get('https://example.test/stable', 'windows.json') as stream:
                        stream.read()
                client.return_value.close.assert_called_once()
                client.return_value.request.assert_called_once_with(
                    'GET', '/stable/windows.json', headers={'User-Agent': 'WORLDSEED'})

    def test_cursor_tip_hotspot_and_active_glint(self):
        from worldseed.ui.field_cursor import HOTSPOT, needle
        self.assertEqual(needle().get_at(HOTSPOT).a, 255)
        self.assertEqual(needle().get_at((31, 31)).a, 0)
        self.assertNotEqual(needle().get_at((23, 3)), needle(True).get_at((23, 3)))

    def test_landscapes_cycle_blend_resize_and_hold_for_reduced_motion(self):
        from worldseed.ui.landscapes import Landscape, PERIOD, DISSOLVE
        land = Landscape(pg)
        self.assertGreaterEqual(len(land.paths), 30)
        target = pg.Surface((321, 191))
        for i in range(len(land.paths)):
            now = land.epoch + i*PERIOD
            self.assertEqual(land.phase(now), (i, 0))
            self.assertEqual(land.phase(now, True), (0, 0))
            phase = land.phase(now+PERIOD-DISSOLVE//2)
            self.assertTrue(120 < phase[1] < 140)
            land.paint(target, phase)
            self.assertLessEqual(len(land.frames), 2)
        self.assertEqual(land.phase(land.epoch + len(land.paths)*PERIOD), (0, 0))
        land.paint(pg.Surface((512, 200)), (0, 0))
        self.assertLessEqual(len(land.frames), 2)
