"""On-demand checks against the same Windows GPU builds distributed by CI."""
from __future__ import annotations

from dataclasses import dataclass
from concurrent.futures import CancelledError
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen
import webbrowser
import zipfile

REPOSITORY = 'ReleMai/WORLDSEED'
WORKFLOW = 'actions/workflows/windows-gpu-candidate.yml/runs'
SHA = re.compile('[0-9a-f]{40}')


@dataclass(frozen=True)
class Download:
    commit: str
    run: int
    artifact: int
    digest: str
    size: int

    @property
    def link(self):
        return f'https://github.com/{REPOSITORY}/actions/runs/{self.run}/artifacts/{self.artifact}'


def _get(endpoint: str) -> dict:
    request = Request(f'https://api.github.com/repos/{REPOSITORY}/{endpoint}',
                      headers={'User-Agent': 'WORLDSEED-Launcher', 'Accept': 'application/vnd.github+json'})
    with urlopen(request, timeout=8) as response:
        return json.loads(response.read(2_000_000))


def fetch_updates(installed: str):
    """Only offer verified descendants from a successful main-branch package run."""
    runs = _get(WORKFLOW + '?branch=main&status=success&per_page=5')['workflow_runs']
    notes = []
    newest = None
    for run in runs:
        if run['event'] not in ('push', 'workflow_dispatch') or run['head_branch'] != 'main':
            continue
        commit = run['head_sha']
        if not SHA.fullmatch(commit) or run['conclusion'] != 'success':
            continue
        if newest is None:
            newest = run
        message = ' '.join(run['head_commit']['message'].split())
        notes.append((f"Windows build  /  {commit[:8]}", message))
    if not notes:
        return notes, 'No published Windows builds found.', None
    if not SHA.fullmatch(installed):
        return notes, 'Build history refreshed. Local version unknown.', None
    commit = newest['head_sha']
    if commit != installed:
        status = _get(f'compare/{installed}...{commit}?per_page=1')['status']
        if status == 'behind':
            return notes, 'Installed build is newer than the feed.', None
        if status != 'ahead':
            return notes, 'Build history differs. Check GitHub.', None
    else:
        return notes, 'You have the latest Windows build.', None
    run = int(newest['id'])
    for item in _get(f'actions/runs/{run}/artifacts')['artifacts']:
        if item['name'] != 'WORLDSEED-Windows-GPU-CANDIDATE-' + commit or item['expired']:
            continue
        digest = (item.get('digest') or '').removeprefix('sha256:')
        size = int(item['size_in_bytes'])
        if re.fullmatch('[0-9a-f]{64}', digest) and 0 < size <= 2_000_000_000:
            update = Download(commit, run, int(item['id']), digest, size)
            return notes, f'New build {commit[:8]}  /  {size // 1_000_000} MB', update
    return notes, 'No current Windows download available.', None


def verify_archive(path: Path, update: Download):
    if path.stat().st_size != update.size:
        raise ValueError('Incomplete download')
    checksum = sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            checksum.update(chunk)
    if checksum.hexdigest() != update.digest:
        raise ValueError('Checksum mismatch')
    with zipfile.ZipFile(path) as bundle:
        if (json.loads(bundle.read('GPU_BUILD.json'))['commit'] != update.commit
                or 'WORLDSEED_GPU.exe' not in bundle.namelist()
                or 'WORLDSEED Launcher.exe' not in bundle.namelist()):
            raise ValueError('Unexpected Windows package')


def _transfer(command, temp, size, progress, cancel):
    """The child writes to disk directly. Only a lack of progress counts as a stall."""
    with temp.open('wb') as out, subprocess.Popen(
            command, stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            cwd=temp.parent, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
        last, changed = 0, time.monotonic()
        try:
            while proc.poll() is None:
                if cancel and cancel.is_set():
                    raise CancelledError
                count = os.fstat(out.fileno()).st_size
                if count > size:
                    raise ValueError('Unexpected download size')
                if count > last:
                    last, changed = count, time.monotonic()
                    if progress:
                        progress(count)
                elif time.monotonic() - changed > 90:
                    raise TimeoutError('Download stalled')
                try:
                    proc.wait(timeout=0.4)
                except subprocess.TimeoutExpired:
                    pass
            return proc.returncode == 0
        finally:
            if proc.poll() is None:
                proc.kill()


def download(update: Download, directory: Path, *, progress=None, cancel=None) -> Path | None:
    """GitHub requires sign-in for Actions downloads. Never install or execute the ZIP."""
    gh = Path(os.environ.get('ProgramFiles', '')) / 'GitHub CLI' / 'gh.exe'
    if gh.is_absolute() and gh.is_file():
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / f'WORLDSEED-{update.commit[:10]}-{update.artifact}.zip'
        if destination.exists():
            try:
                verify_archive(destination, update)
                return destination
            except (ValueError, KeyError, zipfile.BadZipFile):
                # Keep the previous file until a clean replacement is verified.
                pass
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            temp = Path(staging) / 'download.zip'
            endpoint = f'repos/{REPOSITORY}/actions/artifacts/{update.artifact}/zip'
            command = [str(gh), 'api', '--hostname', 'github.com', endpoint]
            if _transfer(command, temp, update.size, progress, cancel):
                verify_archive(temp, update)
                if cancel and cancel.is_set():
                    raise CancelledError
                temp.replace(destination)
                return destination
    if cancel and cancel.is_set():
        raise CancelledError
    if not webbrowser.open(update.link):
        raise OSError('Could not open GitHub')
    return None
