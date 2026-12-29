"""Exercise signed installer upgrades without running binaries or contacting a server."""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import run_launcher as launcher
from tools import player_release
from worldseed import __version__
from worldseed.ui import launcher_updates as feed


class WindowsSetupTests(unittest.TestCase):
    def setUp(self):
        launcher.pg.font.init()
        self.addCleanup(launcher.font.cache_clear)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root / 'Installed Game'
        self.app.mkdir()
        self.marker = self.app / 'installed.ini'
        self.marker.touch()
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(feed, 'PUBLIC_KEY', self.key.public_key().public_bytes_raw()))
        self.enterContext(patch.multiple(launcher, ROOT=self.app, RUNTIME=self.root, FROZEN=True))
        self.enterContext(patch.object(launcher, 'installed_commit', return_value='a'*40))
        self.setup = self.root / f'WORLDSEED-Setup-{__version__}.exe'
        self.setup.write_bytes(b'MZ sample for signature check')
        player_release.sign_release(self.setup, 'New season', self.key, commit='b'*40)
        self.item, _ = feed.read_release((self.root/'windows.json').read_bytes(), self.root, time.time())

    def test_version_order_and_malformed_components(self):
        self.assertEqual(feed.display_version(feed.INSTALLED), __version__)
        self.assertGreater(feed.build_number('2.0.0'), feed.build_number('1.999.999'))
        self.assertGreater(feed.build_number('1.10.0'), feed.build_number('1.9.998'))
        for value in ('01.0.0', '1.0', '1.0.dev', '-1.0.0', '0.1000.0'):
            with self.assertRaises(ValueError):
                feed.build_number(value)

    def test_full_installed_check_transfer_and_setup(self):
        state = launcher.Launcher()
        self.assertTrue(state.enrolled)
        self.assertEqual(feed.source_for(self.app, self.root), feed.GITHUB)
        with patch.object(feed, 'INSTALLED', feed.INSTALLED - 1), \
                patch.object(launcher, 'INSTALLED', feed.INSTALLED - 1), \
                patch.object(feed, '_get', side_effect=lambda source, name: (self.root / name).open('rb')), \
                patch.object(launcher, 'Thread') as thread, patch.object(launcher.subprocess, 'Popen') as spawn:
            state._fetch(None)
            self.assertTrue(state.tick())
            self.assertEqual(thread.call_args.kwargs['args'][0].filename, self.setup.name)
            self.assertFalse(state.enabled('play'))
            state._fetch(state.update)
            self.assertFalse(state.tick())
            spawn.assert_called_once()
            args, = spawn.call_args.args
            self.assertEqual(Path(args[0]).read_bytes(), self.setup.read_bytes())
            self.assertIn('/DIR=' + str(self.app), args)
            self.assertIn('/UPDATE=1', args)
            self.assertEqual(spawn.call_args.kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1')

    def test_installer_rechecked_and_never_started_for_wrong_path_or_portable_game(self):
        target = feed.download(self.item, self.root / 'Updates')
        with patch.object(launcher, 'INSTALLED', feed.INSTALLED-1), patch.object(launcher.subprocess, 'Popen') as spawn:
            with self.assertRaises(feed.ReleaseError):
                launcher.install_update(self.setup, self.item)
            target.write_bytes(b'MZ altered')
            with self.assertRaises(feed.ReleaseError):
                launcher.install_update(target, self.item)
            self.assertEqual(feed.download(self.item, target.parent).read_bytes(), self.setup.read_bytes())
            self.marker.unlink()
            with self.assertRaises(feed.ReleaseError):
                launcher.install_update(target, self.item)
            spawn.assert_not_called()

    def test_offline_resume_and_cancellation_do_not_invoke_setup(self):
        for playing in (True, False):
            state = launcher.Launcher()
            with patch.object(launcher, 'Thread') as thread, patch.object(launcher, 'install_update') as install:
                if playing:
                    with patch.object(launcher, 'start_game') as game:
                        game.return_value.poll.return_value = None
                        state.activate('play')
                state.results.put(('feed', ([], 'New build', self.item)))
                self.assertTrue(state.tick())
                if playing:
                    thread.assert_not_called()
                else:
                    state.activate('update')
                    state.results.put(('download', self.setup))
                    self.assertTrue(state.tick())
                    self.assertTrue(state.enabled('play'))
                install.assert_not_called()

    def test_official_asset_hops_only_and_custom_host_override(self):
        with patch.object(feed, 'HTTPSConnection') as conn:
            response = conn.return_value.getresponse.return_value.__enter__.return_value
            response.status = 302
            response.getheader.return_value = 'https://attacker.test/file'
            with self.assertRaises(OSError), feed._get(feed.GITHUB, 'windows.json'):
                self.fail('Unsafe redirect')
            response.getheader.side_effect = [
                'https://github.com/ReleMai/WORLDSEED/releases/download/v1.2.3/windows.json',
                'https://release-assets.githubusercontent.com/file?id=123']
            good = io.BytesIO(b'ok')
            good.status = 200
            conn.return_value.getresponse.return_value.__enter__.side_effect = [response, response, good]
            with feed._get(feed.GITHUB, 'windows.json') as stream:
                self.assertEqual(stream.read(), b'ok')
        (self.app/'channel.txt').write_text('https://example.org/releases/')
        self.assertEqual(feed.source_for(self.app, self.root), 'https://example.org/releases')
        raw = json.loads((self.root/'windows.json').read_bytes())
        raw['release']['format'] = 'zip'
        with self.assertRaises(feed.ReleaseError):
            feed.read_release(json.dumps(raw).encode(), self.root, time.time())
