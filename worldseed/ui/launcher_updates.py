"""Read signed Windows releases from a publisher directory or an HTTPS origin."""
from __future__ import annotations

from concurrent.futures import CancelledError
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urlsplit
import zipfile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from worldseed.config import ENGINE_VERSION

PUBLIC_KEY = bytes.fromhex('feaa185d26c08f8983bd5a1e7dc4a5077b1eec2608ba1cc79233c7a93784891a')
CHANNEL = 'worldseed-windows-stable-v1'
SHA = re.compile('[0-9a-f]{40}')
INSTALLED = int(ENGINE_VERSION.rsplit('dev', 1)[1])
LIMIT = 32768


class ReleaseError(ValueError):
    """A short, player-facing reason for rejecting an update."""


@dataclass(frozen=True)
class Download:
    commit: str
    version: int
    expires: int
    digest: str
    size: int
    source: str | Path = ''

    @property
    def filename(self):
        return f'WORLDSEED-Windows-{self.version}.zip'


def source_for(root: Path, runtime: Path):
    # A channel can be hosted on a private static origin or mirrored offline.
    for config in (runtime / 'channel.txt', root / 'channel.txt'):
        if config.is_file():
            return https_base(config.read_text(encoding='utf-8-sig').strip())
    return runtime / 'Channel'


def https_base(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None
            or parsed.port not in (None, 443) or parsed.query or parsed.fragment or '\\' in value
            or not re.fullmatch(r'/[a-zA-Z0-9_./-]*|', parsed.path) or '..' in parsed.path):
        raise ReleaseError('Invalid update address.')
    return value.rstrip('/')


@contextmanager
def _get(source, filename):
    if isinstance(source, Path):
        with (source / filename).open('rb') as stream:
            yield stream
        return
    url = urlsplit(https_base(source))
    # Never follow a redirect to another origin or send credentials.
    conn = HTTPSConnection(url.hostname, timeout=12)
    try:
        conn.request('GET', url.path + '/' + filename, headers={'User-Agent': 'WORLDSEED'})
        with conn.getresponse() as response:
            if response.status != 200:
                raise OSError('Release unavailable')
            yield response
    finally:
        conn.close()


def signed_bytes(metadata):
    return json.dumps(metadata, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def read_release(raw, source, now):
    try:
        if len(raw) > LIMIT:
            raise ValueError
        envelope = json.loads(raw)
        data = envelope['release']
        signature = bytes.fromhex(envelope['signature'])
        Ed25519PublicKey.from_public_bytes(PUBLIC_KEY).verify(signature, signed_bytes(data))
        version, size = data['version'], data['size']
        issued, expires = data['issued'], data['expires']
        if (data['channel'] != CHANNEL or any(type(x) is not int for x in (version, size, issued, expires))
                or not 1 <= version < 10**9 or not 0 < size <= 2_000_000_000
                or not SHA.fullmatch(data['commit']) or not re.fullmatch('[0-9a-f]{64}', data['sha256'])
                or not isinstance(data['notes'], str) or not 1 <= len(data['notes']) <= 2000):
            raise ValueError
        if not issued - 300 <= now < expires or not 0 < expires-issued <= 90*86400:
            raise ReleaseError('Release expired or clock incorrect.')
        return Download(data['commit'], version, expires, data['sha256'], size, source), data['notes']
    except ReleaseError:
        raise
    except (InvalidSignature, KeyError, ValueError, TypeError, RecursionError) as exc:
        raise ReleaseError('Update verification failed.') from exc


def fetch_updates(installed: str, root: Path, runtime: Path):
    source = source_for(root, runtime)
    try:
        with _get(source, 'windows.json') as stream:
            item, notes = read_release(stream.read(LIMIT + 1), source, time.time())
    except FileNotFoundError:
        return [], 'No release connected. Play offline.', None
    if not SHA.fullmatch(installed):
        raise ReleaseError('Unknown installed build.')
    record = runtime / 'Updates' / 'latest.json'
    previous = json.loads(record.read_text(encoding='utf-8')) if record.is_file() else {}
    if not isinstance(previous, dict) or type(previous.get('version', 0)) is not int:
        raise ReleaseError('Invalid release history.')
    if item.version < max(INSTALLED, previous.get('version', 0)):
        raise ReleaseError('Older release rejected.')
    if ((item.version == INSTALLED and item.commit != installed)
            or (item.version == previous.get('version') and item.digest != previous.get('digest'))):
        raise ReleaseError('Conflicting release rejected.')
    if item.version > previous.get('version', 0):
        record.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=record.parent, delete=False, mode='w') as temp:
            json.dump(dict(version=item.version, digest=item.digest), temp)
        os.replace(temp.name, record)
    if item.version == INSTALLED:
        return [], 'You have the latest Windows build.', None
    return [(f'Windows  /  {item.version}', notes)], f'New build {item.version}  /  {item.size // 1_000_000} MB', item


def verify_archive(path: Path, update: Download):
    if path.stat().st_size != update.size:
        raise ReleaseError('Incomplete download.')
    checksum = sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            checksum.update(chunk)
    if checksum.hexdigest() != update.digest:
        raise ReleaseError('Checksum mismatch.')
    with zipfile.ZipFile(path) as bundle:
        if (json.loads(bundle.read('GPU_BUILD.json'))['commit'] != update.commit
                or 'WORLDSEED_GPU.exe' not in bundle.namelist()
                or 'WORLDSEED Launcher.exe' not in bundle.namelist()):
            raise ReleaseError('Unexpected Windows package.')


def download(update: Download, directory: Path, *, progress=None, cancel=None):
    """Validate in a private temporary file. Never execute or extract a download."""
    if update.expires <= time.time():
        raise ReleaseError('Release expired. Check again.')
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / update.filename
    if destination.exists():
        verify_archive(destination, update)
        return destination
    with tempfile.NamedTemporaryFile(dir=directory, suffix='.part', delete=False) as handle:
        path = Path(handle.name)
    try:
        count = 0
        with _get(update.source, update.filename) as stream, path.open('wb') as out:
            while True:
                if cancel and cancel.is_set():
                    raise CancelledError
                chunk = stream.read(min(1024 * 1024, update.size - count + 1))
                if not chunk:
                    break
                count += len(chunk)
                if count > update.size:
                    raise ReleaseError('Unexpected download size.')
                out.write(chunk)
                if progress:
                    progress(count)
        verify_archive(path, update)
        if cancel and cancel.is_set():
            raise CancelledError
        os.replace(path, destination)
        return destination
    finally:
        path.unlink(missing_ok=True)
