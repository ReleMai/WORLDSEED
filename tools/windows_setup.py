"""Freeze a clean checkout, export the player runtime and compile its installer."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))

from tools.package_gpu_playtest import build
from tools.player_release import export
from worldseed import __version__


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--iscc', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output, work = args.output.resolve(), args.work.resolve()
    compiler = args.iscc.resolve(strict=True)
    if subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT):
        parser.error('Commit the validated source before packaging')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    setup = output / f'WORLDSEED-Setup-{__version__}.exe'
    if setup.exists() or (output / 'windows.json').exists():
        parser.error('Use a fresh output directory for each version')
    player = work / 'Player'
    if output.is_relative_to(player):
        parser.error('Keep output outside the player runtime')
    candidate = build(work, commit)
    export(candidate, player)
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(compiler), '/Q', f'/DGameDir={player}', f'/DGameVersion={__version__}',
                    f'/O{output}', str(ROOT / 'packaging/windows/WORLDSEED.iss')],
                   cwd=ROOT, timeout=300, check=True)
    if not setup.is_file():
        raise RuntimeError('Installer compiler produced no output')
    print(f'{setup}  {commit}')


if __name__ == '__main__':
    main()
