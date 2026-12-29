"""Export only game runtime files, then sign a verified Windows package offline."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
import zipfile

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from tools.package_gpu_playtest import NAME, DESKTOP, FIXED_ZIP_TIME, validate_bundle
from worldseed.ui import launcher_updates as feed

EXCLUDED = {'.md', '.py', '.pyw', '.ps1', '.bat', '.cmd', '.db', '.db-wal', '.db-shm', '.db-journal', '.sav', '.sqlite', '.sqlite3', '.wsave', '.dpapi', '.log', '.sh', '.spec'}
REQUIRED = (NAME + '.exe', DESKTOP + '.exe', 'GPU_BUILD.json')


def export(candidate: Path, output: Path):
    info = validate_bundle(candidate)
    output.mkdir(parents=True, exist_ok=False)
    for name in REQUIRED[:-1]:
        shutil.copyfile(candidate / name, output / name)
    manifest = {'build_kind': 'windows', 'commit': info['commit'], 'version': feed.INSTALLED,
                'display_version': feed.display_version(feed.INSTALLED)}
    (output / 'GPU_BUILD.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    for path in (candidate / '_internal').rglob('*'):
        if (not path.is_file() or path.suffix.lower() in EXCLUDED
                or any(part.lower() in ('saves', 'source_items') for part in path.relative_to(candidate).parts)):
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(candidate.resolve()):
            raise ValueError(f'Unexpected runtime link {path}')
        target = output / path.relative_to(candidate)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    if len(list((output / '_internal/worldseed/assets/landscapes').glob('*.jpg'))) < 30:
        raise ValueError('Missing title paintings')


def archive_game(folder: Path, release: Path):
    release.mkdir(parents=True, exist_ok=True)
    target = release / f'WORLDSEED-Windows-{feed.INSTALLED}.zip'
    if set(p.name for p in folder.iterdir()) != {*REQUIRED, '_internal'}:
        raise ValueError('Unexpected top level files')
    with zipfile.ZipFile(target, 'x', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob('*')):
            if not path.is_file():
                continue
            if path.suffix.lower() in EXCLUDED or path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f'Unexpected release file {path}')
            name = path.relative_to(folder).as_posix()
            entry = zipfile.ZipInfo(name, FIXED_ZIP_TIME)
            entry.compress_type = zipfile.ZIP_DEFLATED
            with path.open('rb') as stream, archive.open(entry, 'w') as out:
                shutil.copyfileobj(stream, out, 1024*1024)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise ValueError('Damaged package')
    return target


def sign_release(archive, notes, private_key, *, commit=None):
    with archive.open('rb') as src:
        digest = hashlib.file_digest(src, 'sha256').hexdigest()
    setup = archive.suffix == '.exe'
    if setup:
        if not feed.SHA.fullmatch(commit or ''):
            raise ValueError('Installer signing needs the bundled commit')
        identity = dict(version=feed.INSTALLED, commit=commit)
    else:
        with zipfile.ZipFile(archive) as bundle:
            identity = json.loads(bundle.read('GPU_BUILD.json'))
    now = int(time.time())
    metadata = dict(channel=feed.CHANNEL, format='setup' if setup else 'zip', version=identity['version'], issued=now, expires=now+60*86400,
                    sha256=digest, size=archive.stat().st_size, commit=identity['commit'], notes=notes)
    signed = dict(release=metadata, signature=private_key.sign(feed.signed_bytes(metadata)).hex())
    encoded = json.dumps(signed, indent=2).encode()
    item, _ = feed.read_release(encoded, archive.parent, now)
    if archive.name != item.filename or item.version != feed.INSTALLED:
        raise ValueError('Incorrect release version')
    feed.verify_archive(archive, item)
    archive.with_suffix(archive.suffix + '.sha256').write_text(digest + '  ' + archive.name + '\n', encoding='ascii')
    temp = archive.parent / 'windows.json.tmp'
    temp.write_bytes(encoded)
    temp.replace(archive.parent / 'windows.json')
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True, dest='action')
    for name in ('export', 'archive'):
        cmd = actions.add_parser(name)
        cmd.add_argument('source', type=Path)
        cmd.add_argument('output', type=Path)
    sign = actions.add_parser('sign')
    sign.add_argument('archive', type=Path)
    sign.add_argument('--notes', required=True)
    sign.add_argument('--commit', help='Exact bundled Git commit for Windows setup')
    args = parser.parse_args()
    if args.action == 'export':
        export(args.source, args.output)
    elif args.action == 'archive':
        print(archive_game(args.source, args.output))
    else:
        if sys.stdin.isatty():
            parser.error('Supply release key via protected stdin')
        key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(sys.stdin.readline().strip()))
        print(sign_release(args.archive, args.notes, key, commit=args.commit))


if __name__ == '__main__':
    main()
