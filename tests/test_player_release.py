import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from tests.test_gpu_candidate_package import fake_bundle
from tools import player_release as product
from worldseed.ui import launcher_updates as feed


class PlayerBuildTest(unittest.TestCase):
    def test_private_mirror_serializes_only_runtime_and_verifies_before_staging(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root / 'candidate'
            candidate.mkdir()
            fake_bundle(candidate)
            gallery = candidate / '_internal/worldseed/assets/landscapes'
            gallery.mkdir()
            for n in range(30):
                (gallery / f'{n}.jpg').write_bytes(b'fixture')
            (gallery / 'README.md').write_text('notes')
            (gallery / 'private.py').write_text('notes')
            folder = root / 'player'
            product.export(candidate, folder)
            package = product.archive_game(folder, root / 'Channel')
            with zipfile.ZipFile(package) as bundle:
                self.assertFalse(any(Path(p).suffix in product.EXCLUDED for p in bundle.namelist()))
                self.assertEqual(len([p for p in bundle.namelist() if 'landscapes/' in p]), 30)
            key = Ed25519PrivateKey.generate()
            public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            with patch.object(feed, 'PUBLIC_KEY', public):
                product.sign_release(package, 'Into the woods', key)
                commit = json.loads((folder / 'GPU_BUILD.json').read_text())['commit']
                self.assertIsNone(feed.fetch_updates(commit, folder, root)[2])
                with patch.object(feed, 'INSTALLED', feed.INSTALLED - 1):
                    _, _, item = feed.fetch_updates('b'*40, folder, root)
                    result = feed.download(item, root / 'Updates')
                    self.assertEqual(result.read_bytes(), package.read_bytes())
