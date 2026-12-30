"""Replay identical save copies in Python, with Blood indoor paths, and with both live kernels."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_market import _copy, _display, _prepare
from tools.blood_terrain.play import live_simulation
from tools.blood_terrain.preview import preview_startup
from tools.market_trace import authority, trace
from worldseed import app
from worldseed.sim.commands import WaitCommand

ARMS = ("python", "paths", "engine")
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


def trial(base, arm, frames, wait, resolution="simulation"):
    with _copy(base, False) as (sim, load_ms), ExitStack() as scope:
        stats = {}
        worker_ms = 0.0
        if arm != "python":
            start = perf_counter()
            stats = scope.enter_context(live_simulation(sim, verify=arm == "verify", paths_only=arm == "paths"))
            worker_ms = 1000 * (perf_counter() - start)
        with _display(resolution, base.parent) as term:
            run = trace(sim, warmup=10, frames=frames, terminal=term)
        expected = {k: run[k] for k in ("initial_sha256", "final_sha256", "trajectory_sha256", "start",
                                        "measured_start", "end", "movement", "db_row_changes",
                                        "ai_local_path", "generated_chunks", "script_backlog_minutes")}
        before = sim.clock.minute
        start = perf_counter()
        sim.execute(WaitCommand(sim.player_id, wait))
        wait_ms = 1000 * (perf_counter() - start)
        expected.update(after_wait=authority(sim), waited=sim.clock.minute - before)
        if expected["waited"] != wait or not run["movement"]["moving_frames"]:
            raise AssertionError("replay failed to move or complete the wait")
        if any(stage.get("errors") for stage in stats.values()):
            raise AssertionError(f"native worker errors: {stats}")
        return expected, dict(load_ms=load_ms, worker_ms=worker_ms, wait_ms=wait_ms, calls=stats,
                              display=run.get("display"), visible=run["visible_counts_sha256"],
                              simulation=run["phases"]["simulation"], presentation=run["phases"].get("presentation"),
                              over_ms=run["over_ms"], **run["phases"]["wall"])


def benchmark(base, scene, rounds, frames, wait):
    info = _prepare(base) if scene == "market" else wilderness(base)
    reference = None

    def run(arm):
        nonlocal reference
        expected, timing = trial(base, arm, frames, wait)
        if reference is None:
            reference = expected
        elif expected != reference:
            changed = [k for k in reference if expected[k] != reference[k]]
            raise AssertionError(f"{scene} {arm} replay mismatch in {changed}")
        print(f"{scene} {arm} mean {timing['mean_ms']:.3f}ms p95 {timing['p95_ms']:.3f}ms "
              f"wait {timing['wait_ms']:.2f}ms", flush=True)
        return timing

    samples = []
    for i in range(rounds):
        shift = i % len(ARMS)
        samples.append({arm: run(arm) for arm in ARMS[shift:] + ARMS[:shift]})
    verified = run("verify")["calls"]
    if scene == "market" and not all(stage["batches"] for stage in verified.values()):
        raise AssertionError(f"missing live kernel coverage: {verified}")
    if (verified["paths"]["verified"] != verified["paths"]["batches"]
            or verified["activity"]["verified"] != verified["activity"]["queries"]):
        raise AssertionError("incomplete live comparison")
    medians = {arm: {k: median(row[arm][k] for row in samples) for k in KEYS} for arm in ARMS}
    print("Matched all replays", medians, verified)
    return dict(scene=scene, fixture=info, frames=frames, warmup=10, matched=reference,
                median_ms=medians, verified=verified, samples=samples)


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


if __name__ == "__main__":
    main()
