"""Opt-in market benchmark. See docs/handoffs/ENGINE_BASELINE.md."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import gc
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.market_boundaries import measure_boundaries
from tools.market_fixture import SEED, load_market, make_market
from tools.market_gpu import monitor_gpu
from tools.market_trace import FPS, LEG, MAX_FRAMES, trace
from worldseed import app, config


def _query(*command):
    try:
        return subprocess.check_output(command, cwd=ROOT, text=True, timeout=5,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.SubprocessError):
        return None


def _host():
    packages = {}
    for name in ('pygame-ce', 'pygame', 'glcontext', 'moderngl', 'Pillow'):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    status = _query('git', 'status', '--porcelain', '--', 'tools', 'worldseed')
    cpu = platform.processor()
    if sys.platform == 'win32':
        cpu = _query('powershell.exe', '-NoProfile', '-Command',
                     '(Get-CimInstance Win32_Processor).Name') or cpu
    return dict(revision=_query('git', 'rev-parse', 'HEAD'),
                modified_sources=bool(status) if status is not None else None,
                os=platform.platform(), cpu=cpu, python=platform.python_version(),
                packages=packages, peak_working_set_bytes=None)


def _prepare(base):
    start = perf_counter()
    ctx = make_market(base)
    try:
        setup_ms = (perf_counter() - start) * 1000
        versions = {k: ctx.db.get_meta(k) for k in (
            'engine_version', 'save_schema', 'worldgen_version', 'resourcegen_version',
            'hydrology_version', 'hydrology_morphology_version', 'coast_morphology_version',
            'settlement_plan_version', 'routegen_version')}
        app._save(ctx, backup=False)
        return dict(seed=SEED, seed_hex=ctx.db.get_meta('world_seed'), versions=versions,
                    mod_hash=ctx.sim.mod_hash, new_world_and_staging_ms=setup_ms,
                    checkpoint_bytes=base.stat().st_size)
    finally:
        ctx.db.close()


@contextmanager
def _copy(base, distant):
    gc.collect()
    with tempfile.TemporaryDirectory(dir=base.parent) as tmp:
        path = shutil.copyfile(base, Path(tmp) / 'replay.db')
        start = perf_counter()
        ctx = load_market(path, distant)
        try:
            yield ctx.sim, (perf_counter() - start) * 1000
        finally:
            ctx.db.close()


@contextmanager
def _display(resolution, folder):
    if resolution == 'simulation':
        yield None
        return
    from worldseed.ui import startup_options
    from worldseed.ui.gpu_terminal import GpuTerminal

    with patch.dict(os.environ, WORLDSEED_GPU_SIZE=resolution, WORLDSEED_GPU_SMOKE_FRAMES='0',
                    WORLDSEED_GPU_REPORT=str(folder / 'gpu.json'), WORLDSEED_REDUCED_MOTION='0',
                    SDL_AUDIODRIVER='dummy'), patch.object(startup_options, 'OPTIONS_PATH', folder / 'prefs.json'):
        term = GpuTerminal()
        term.enter()
        try:
            monitor_gpu(term)
            yield term
        finally:
            term.restore()


def compare_pair(local, distant):
    """Withhold the comparison if actor load, script, display or replay differs."""
    same = (local['parity'] and distant['parity']
            and local['trajectory_sha256'] == distant['trajectory_sha256']
            and local['visible_counts_sha256'] == distant['visible_counts_sha256']
            and local.get('display') == distant.get('display')
            and all(local[key]['active_ids_sha256'] == distant[key]['active_ids_sha256']
                    for key in ('start', 'measured_start', 'end')))
    change = None
    if same and all('ordinary_wall' in row['phases'] for row in (local, distant)):
        baseline = local['phases']['ordinary_wall']['p95_ms']
        if baseline:
            change = (distant['phases']['ordinary_wall']['p95_ms'] / baseline - 1) * 100
    return dict(local_checks_match=same, ordinary_p95_change_pct=change)


def benchmark(args):
    report = dict(host=_host(), script=dict(
        warmup=args.warmup, frames=args.frames, repeats=args.repeats, resolution=args.resolution,
        load=args.load, boundaries=args.boundaries,
        dt_seconds=1 / FPS, alternating_east_west_frames=LEG,
        seconds_per_game_minute=config.REALTIME_SECONDS_PER_GAME_MINUTE,
        shorter_than_reference=args.frames < 600 or args.warmup < 120 or args.repeats < 3),
        gpu_execution_ms=None, real_time_debt_ms=None,
        controls={}, runs=[], pairs=[], boundaries={}, complete=False)

    def write():
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')

    loads = ['local', 'distant'] if args.load == 'paired' else [args.load]
    with tempfile.TemporaryDirectory(prefix='ws-market-') as tmp:
        base = Path(tmp) / 'base.db'
        print('Preparing disposable market', flush=True)
        report['fixture'] = _prepare(base)
        write()
        for load in loads:
            with _copy(base, load == 'distant') as (sim, _):
                control = trace(sim, args.warmup, args.frames, observe=False)
                report['controls'][load] = control
        write()
        for repeat in range(args.repeats):
            pair = {}
            for load in loads if repeat % 2 == 0 else reversed(loads):
                print(f'{load} replay {repeat + 1}', flush=True)
                with _copy(base, load == 'distant') as (sim, setup_ms):
                    start = perf_counter()
                    with _display(args.resolution, base.parent) as term:
                        display_ms = (perf_counter() - start) * 1000 if term else None
                        run = trace(sim, args.warmup, args.frames, term)
                    control = report['controls'][load]
                    differences = [k for k in control if control[k] != run[k]]
                    run.update(load=load, repeat=repeat + 1, reload_and_staging_ms=setup_ms,
                               display_setup_ms=display_ms, parity=not differences, differences=differences)
                    report['runs'].append(run)
                    pair[load] = run
                    write()
                    print(f"p95 {run['phases']['wall']['p95_ms']:.2f} ms, differences {differences}", flush=True)
                    if differences:
                        raise RuntimeError('Replay diverged from the uninstrumented control')
                    if args.boundaries and repeat == args.repeats - 1:
                        print(f'{load} boundary probes', flush=True)
                        report['boundaries'][load] = measure_boundaries(sim)
                        write()
            if len(pair) == 2:
                report['pairs'].append(compare_pair(**pair))
    if sys.platform == 'win32':
        peak = _query('powershell.exe', '-NoProfile', '-Command',
                      f'(Get-Process -Id {os.getpid()}).PeakWorkingSet64')
        if peak and peak.isdigit():
            report['host']['peak_working_set_bytes'] = int(peak)
    report['complete'] = True
    write()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resolution', choices=['1920x1080', '2560x1392', 'simulation'], default='1920x1080')
    parser.add_argument('--load', choices=['paired', 'local', 'distant'], default='paired')
    parser.add_argument('--warmup', type=int, default=120)
    parser.add_argument('--frames', type=int, default=600)
    parser.add_argument('--repeats', type=int, choices=[1, 2, 3], default=3)
    parser.add_argument('--boundaries', action='store_true', help='also advance scratch copies beyond movement')
    parser.add_argument('--output', required=True, type=Path, help='new JSON file')
    args = parser.parse_args()
    if not (0 <= args.warmup <= MAX_FRAMES and 1 <= args.frames <= MAX_FRAMES):
        parser.error(f'warmup must be 0..{MAX_FRAMES} and frames 1..{MAX_FRAMES}')
    if args.output.suffix.lower() != '.json':
        parser.error('choose a new .json file')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        args.output.touch(exist_ok=False)
    except FileExistsError:
        parser.error('output exists, choose a new filename')
    benchmark(args)
    print(f'Report saved to {args.output}')


if __name__ == '__main__':
    main()
