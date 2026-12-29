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
GITHUB = 'https://github.com/ReleMai/WORLDSEED/releases/latest/download'


def build_number(version):
    """Three decimal places per component preserve semantic version ordering."""
    if not re.fullmatch(r'(0|[1-9]\d{0,2})(\.(0|[1-9]\d{0,2})){2}', version, re.ASCII):
        raise ValueError('Expected major.minor.patch with components between 0 and 999')
    major, minor, patch = map(int, version.split('.'))
    return major * 1_000_000 + minor * 1000 + patch


def display_version(number):
    return f'{number // 1_000_000}.{number // 1000 % 1000}.{number % 1000}'


INSTALLED = build_number(ENGINE_VERSION)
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
    installer: bool = False

    @property
    def filename(self):
        if self.installer:
            return f'WORLDSEED-Setup-{display_version(self.version)}.exe'
        return f'WORLDSEED-Windows-{self.version}.zip'


def source_for(root: Path, runtime: Path):
    # A channel can be hosted on a private static origin or mirrored offline.
    for config in (runtime / 'channel.txt', root / 'channel.txt'):
        if config.is_file():
            return https_base(config.read_text(encoding='utf-8-sig').strip())
    if not (root / 'installed.ini').is_file() and (runtime / 'Channel/windows.json').is_file():
        return runtime / 'Channel'
    return GITHUB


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
    target = url.path + '/' + filename
    # Only the official mirror needs a tagged release hop and a temporary asset URL.
    for _ in range(3):
        conn = HTTPSConnection(url.hostname, timeout=12)
        try:
            conn.request('GET', target, headers={'User-Agent': 'WORLDSEED'})
            with conn.getresponse() as response:
                if response.status == 200:
                    yield response
                    return
                if source == GITHUB and response.status == 404 and filename == 'windows.json':
                    raise FileNotFoundError
                if source != GITHUB or response.status not in (301, 302, 307, 308):
                    raise OSError('Release unavailable')
                url = urlsplit(response.getheader('Location', ''))
                tagged = url.netloc == 'github.com' and re.fullmatch(
                    r'/ReleMai/WORLDSEED/releases/download/v[0-9.]+/' + re.escape(filename), url.path)
                if (url.scheme != 'https' or url.fragment or not
                        (tagged or url.netloc == 'release-assets.githubusercontent.com')):
                    raise OSError('Unexpected release address')
                target = url.path + ('?' + url.query if url.query else '')
        finally:
            conn.close()
    raise OSError('Too many redirects')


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
        kind = data.get('format', 'zip')
        if kind not in ('zip', 'setup'):
            raise ValueError
        return Download(data['commit'], version, expires, data['sha256'], size, source, kind == 'setup'), data['notes']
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
        return [], 'No Windows release published yet.', None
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
    label = display_version(item.version) if item.installer else str(item.version)
    return [(f'Windows  /  {label}', notes)], f'New build {label}  /  {item.size // 1_000_000} MB', item


def verify_archive(path: Path, update: Download):
    if path.stat().st_size != update.size:
        raise ReleaseError('Incomplete download.')
    checksum = sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            checksum.update(chunk)
    if checksum.hexdigest() != update.digest:
        raise ReleaseError('Checksum mismatch.')
    if update.installer:
        with path.open('rb') as stream:
            if stream.read(2) != b'MZ':
                raise ReleaseError('Invalid Windows installer.')
        return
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
        try:
            verify_archive(destination, update)
            return destination
        except ReleaseError:
            # A damaged cache is replaced only after a successful transfer.
            pass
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
