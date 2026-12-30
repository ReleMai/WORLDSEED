"""Replay identical saves with Python, the previous preview and the Blood simulation worker."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_market import _copy, _display, _prepare
from tools.blood_terrain.play import live_simulation
from tools.blood_terrain.preview import preview_startup
from tools.market_trace import authority, digest, trace
from worldseed import app
from worldseed.sim.commands import WaitCommand

ARMS = ("python", "previous", "engine")
KEYS = ("worker_ms", "mean_ms", "p95_ms", "p99_ms", "worst_ms", "wait_ms")


def wilderness(base):
    seed = "worldseed"
    selection = app.StartSelection(base, True, "Trial", seed.encode().hex(), "Benchmark", "wilderness")
    with preview_startup() as status:
        ctx = app._load_context(selection)
    try:
        if status.backend != "blood":
            raise AssertionError(status.reason)
        app._save(ctx, backup=False)
        return dict(seed=seed, checkpoint_bytes=base.stat().st_size)
    finally:
        ctx.db.close()


def _capture(sim, scope, events):
    """Use only for untimed comparisons, after the real scheduled effects."""
    def record(name):
        method = getattr(sim.npcs, name)

        def observed(minute, *args, **kwargs):
            result = method(minute, *args, **kwargs)
            events.append((name, minute, authority(sim)))
            return result
        return observed

    for name in ("decision_update", "tick_update"):
        scope.enter_context(patch.object(sim.npcs, name, record(name)))


def trial(base, arm, frames, wait, resolution="simulation", *, events=None, profiles=None):
    def measure(phase, function, *args, **kwargs):
        if profiles is None:
            return function(*args, **kwargs)
        import cProfile
        profiler = cProfile.Profile()
        result = profiler.runcall(function, *args, **kwargs)
        profiler.dump_stats(str(profiles / f"{arm}-{phase}.prof"))
        return result

    with _copy(base, False) as (sim, load_ms), ExitStack() as scope:
        stats = {}
        worker_ms = 0.0
        if arm != "python":
            start = perf_counter()
            stats = scope.enter_context(live_simulation(sim, verify=arm == "verify", previous=arm == "previous"))
            worker_ms = 1000 * (perf_counter() - start)
        if events is not None:
            _capture(sim, scope, events)
        with _display(resolution, base.parent) as term:
            run = measure("play", trace, sim, warmup=10, frames=frames, terminal=term)
        expected = {k: run[k] for k in ("initial_sha256", "final_sha256", "trajectory_sha256", "start",
                                        "measured_start", "end", "movement", "db_row_changes",
                                        "ai_local_path", "generated_chunks", "script_backlog_minutes")}
        movement_calls = {name: stage.copy() for name, stage in stats.items()}
        before = sim.clock.minute
        start = perf_counter()
        measure("wait", sim.execute, WaitCommand(sim.player_id, wait))
        wait_ms = 1000 * (perf_counter() - start)
        expected.update(after_wait=authority(sim), waited=sim.clock.minute - before)
        if events is not None:
            # Include every generated or changed tile and resource row after live planning.
            db = sim.world.delta_source.connection
            for table in ("generated_surface_chunks_v2", "generated_resource_chunks",
                          "physical_plan_deltas", "tile_deltas"):
                rows = sorted(tuple(row) for row in db.execute(f"SELECT * FROM {table}"))
                events.append((table, sim.clock.minute, digest(repr(rows))))
        if expected["waited"] != wait or not run["movement"]["moving_frames"]:
            raise AssertionError("replay failed to move or complete the wait")
        if any(stage.get("errors") for stage in stats.values()):
            raise AssertionError(f"native worker errors: {stats}")
        return expected, dict(load_ms=load_ms, worker_ms=worker_ms, wait_ms=wait_ms, calls=stats,
                              movement_calls=movement_calls, display=run.get("display"), visible=run["visible_counts_sha256"],
                              simulation=run["phases"]["simulation"], presentation=run["phases"].get("presentation"),
                              slowest=run["slowest"], over_ms=run["over_ms"], **run["phases"]["wall"])


def benchmark(base, scene, rounds, frames, wait):
    info = _prepare(base) if scene == "market" else wilderness(base)
    reference = None

    def run(arm, events=None):
        nonlocal reference
        expected, timing = trial(base, arm, frames, wait, events=events)
        if reference is None:
            reference = expected
        elif expected != reference:
            changed = [k for k in reference if expected[k] != reference[k]]
            raise AssertionError(f"{scene} {arm} replay mismatch in {changed}")
        if events is None:
            print(f"{scene} {arm} mean {timing['mean_ms']:.3f}ms p95 {timing['p95_ms']:.3f}ms "
                  f"wait {timing['wait_ms']:.2f}ms", flush=True)
        return timing

    samples = []
    for i in range(rounds):
        shift = i % len(ARMS)
        samples.append({arm: run(arm) for arm in ARMS[shift:] + ARMS[:shift]})
    before, after = [], []
    run("python", before)
    verified = run("verify", after)["calls"]
    if before != after:
        index = next((i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1]),
                     min(len(before), len(after)))
        raise AssertionError(f"event mismatch at {index}: {before[index:index+1]} vs {after[index:index+1]}")
    if scene == "market" and not all(stage["batches"] for k, stage in verified.items() if k not in {"view", "markets", "industry", "husbandry", "kinship"}):
        raise AssertionError(f"missing live kernel coverage: {verified}")
    if (any(verified[k]["verified"] != verified[k]["batches"]
            for k in ("paths", "indoor_motion", "execution", "outdoor", "decisions", "extraction", "window",
                      "spatial", "nature", "labor", "society", "markets", "industry", "husbandry", "kinship"))
            or verified["activity"]["verified"] != verified["activity"]["queries"]
            or verified["schedule"]["verified"] != verified["schedule"]["routines"] + verified["schedule"]["boundaries"]):
        raise AssertionError("incomplete live comparison")
    medians = {arm: {k: median(row[arm][k] for row in samples) for k in KEYS} for arm in ARMS}
    print("Matched all replays", medians, verified)
    return dict(scene=scene, fixture=info, frames=frames, warmup=10, matched=reference,
                median_ms=medians, verified=verified, checkpoints=after, samples=samples)


def rendered(base, report, resolution):
    """Alternate four matched pairs on the original checkpoint. Compare against headless too."""
    samples = []
    view = None
    for i in range(4):
        row = {}
        for arm in (("engine", "python") if i % 2 else ("python", "engine")):
            expected, timing = trial(base, arm, report["frames"], report["matched"]["waited"], resolution)
            changed = [k for k in expected if expected[k] != report["matched"][k]]
            if changed:
                raise AssertionError(f"rendered {arm} replay mismatch in {changed}")
            observed = timing["display"], timing["visible"]
            if view is None:
                view = observed
            if observed != view or not timing["visible"]:
                raise AssertionError("different display or visible entity counts")
            print(f"{resolution} {arm} mean {timing['mean_ms']:.3f}ms p95 {timing['p95_ms']:.3f}ms",
                  flush=True)
            row[arm] = timing
        samples.append(row)
    return dict(samples=samples, median_ms={
        arm: {k: median(row[arm][k] for row in samples) for k in KEYS} for arm in ("python", "engine")
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene", choices=("market", "wilderness"), default="market")
    parser.add_argument("--rounds", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--frames", type=int, default=240)
    parser.add_argument("--wait", type=int, default=10)
    parser.add_argument("--gpu", choices=("1280x720", "1920x1080"), help="Also run four paired GPU replays.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--profile-dir", type=Path,
                        help="After timing, profile two extra replays and save separate play and wait profiles.")
    args = parser.parse_args()
    if not 1 <= args.wait <= 60 or not 30 <= args.frames <= 1024:
        parser.error("use 1..60 wait minutes and 30..1024 frames")

    def save(report):
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")

    with TemporaryDirectory() as tmp:
        base = Path(tmp) / "base.db"
        report = benchmark(base, args.scene, args.rounds, args.frames, args.wait)
        save(report)
        if args.gpu:
            report["rendered"] = rendered(base, report, args.gpu)
            print("Matched rendered replays", report["rendered"]["median_ms"])
            save(report)
        if args.profile_dir:
            args.profile_dir.mkdir(parents=True, exist_ok=True)
            for arm in ("python", "engine"):
                expected, _ = trial(base, arm, args.frames, args.wait, profiles=args.profile_dir)
                if expected != report["matched"]:
                    raise AssertionError(f"{arm} profiled replay mismatch")
            print("Matched profiled replays", args.profile_dir)


if __name__ == "__main__":
    main()
