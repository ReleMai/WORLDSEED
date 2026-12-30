"""Rotate fresh market replays across a reference build and a Blood preview.

Supply a trusted source tree with its own matching DLL for --reference.
Reported frame rates use measured wall times. The scripted movement clock is
independent, so stutters cannot change movement or skip simulation work.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from shutil import copyfile
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BUDGET = 1000 / 60


def deadline_stats(walls):
    """Count every deadline breach, including adjacent frames within one hitch."""
    missed = streak = longest = 0
    for wall in walls:
        if wall > BUDGET:
            missed += 1
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0
    return dict(missed=missed, longest_missed_streak=longest)


def trial(args):
    checkout = ROOT if args.arm == "engine" else args.reference
    sys.path.insert(0, str(checkout))
    from tools import bench_blood_play as bench, market_trace
    from worldseed import app

    if not all(Path(m.__file__).resolve().is_relative_to(checkout) for m in (bench, app)):
        raise RuntimeError(f"Failed to load {checkout}")

    phases = {}
    trace = bench.trace
    finish = market_trace.FrameProfiler.finish
    walls = []
    late_ticks = []
    ticks = []

    def observe(*a, **kw):
        report = trace(*a, **kw)
        phases.update(report["phases"])
        return report

    def record(self, frame, wall, *other):
        walls.append(wall)
        if other[1]:
            # Frame timing is already stopped. Separate first-shift setup from
            # recurring minutes, even if the slowest frame is a tile crossing.
            ticks.append(dict(frame=frame, wall=wall, crossing=other[2], ms=dict(self.current)))
            if wall > BUDGET:
                late_ticks.append((frame, wall))
        return finish(self, frame, wall, *other)

    # Keep the same half-second turns at both input sampling frequencies.
    with (patch.object(market_trace, "FPS", args.hz), patch.object(market_trace, "LEG", args.hz // 2),
          patch.object(market_trace.FrameProfiler, "finish", record), patch.object(bench, "trace", observe)):
        result, sample = bench.trial(args.base, "python" if args.arm == "python" else "engine",
                                     args.hz * args.seconds, 60, args.display)
    if args.display == "1920x1080" and sample["display"]["resolution"] != [1920, 1080]:
        raise RuntimeError(f"Unexpected display size: {sample['display']}")
    if len(walls) != args.hz * args.seconds:
        raise AssertionError(f"Incomplete frame trace, captured {len(walls)}")
    sample.update(**deadline_stats(walls), late_ticks=late_ticks, ticks=ticks, phases=phases, fps=1000 / sample["mean_ms"])
    args.output.write_text(json.dumps([result, sample], allow_nan=False))


def verify(base, hz, seconds, expected, *, season_end=False):
    """Repeat outside the timed section with Python comparisons at each tick."""
    sys.path.insert(0, str(ROOT))
    from tools import bench_blood_play as bench, market_trace

    before, after = [], []
    with patch.object(market_trace, "FPS", hz), patch.object(market_trace, "LEG", hz // 2):
        for mode, events in (("python", before), ("verify", after)):
            result, sample = bench.trial(base, mode, hz * seconds, 60, events=events)
            if expected is None:
                expected = result
            elif result != expected:
                raise AssertionError(f"{mode} headless replay differs from the reference")
    if not before or before != after:
        index = next((i for i, pair in enumerate(zip(before, after)) if pair[0] != pair[1]),
                     min(len(before), len(after)))
        raise AssertionError(f"Checkpoint {index} differs: {before[index:index+1]} vs {after[index:index+1]}")
    if season_end and expected["end"]["minute"] < expected["start"]["minute"] + 3:
        raise AssertionError("Replay did not cross the staged season boundary")
    calls = sample["calls"]
    # The daytime fixture includes woodcutting and field searches. The
    # midnight fixture crosses a season while those workers are off shift.
    required = {"outdoor", "indoor_motion", "execution", "paths", "window", "decisions",
                "spatial", "nature", "society"}
    if season_end:
        required.update(("markets", "industry", "husbandry", "kinship"))
    else:
        required.update(("extraction", "labor"))
    for name in required:
        if not calls[name]["batches"]:
            raise AssertionError(f"Scenario did not exercise {name}")
    for name, stage in calls.items():
        if name not in ("activity", "schedule") and stage["verified"] != stage["batches"]:
            raise AssertionError(f"Incomplete verification for {name}")
    if (calls["activity"]["verified"] != calls["activity"]["queries"]
            or calls["schedule"]["verified"] != calls["schedule"]["routines"] + calls["schedule"]["boundaries"]):
        raise AssertionError("Missing activity or schedule comparisons")
    print(f"Matched {len(after)} checkpoints", flush=True)
    return dict(checkpoints=after, calls=calls)


def benchmark(args, folder):
    arms = ("python", "previous", "engine") if args.reference != ROOT else ("python", "engine")
    if args.base is None:
        sys.path.insert(0, str(ROOT))
        from tools.bench_market import _prepare
        args.base = folder / "base.db"
        _prepare(args.base)
    else:
        # Keep the graphics report and temporary settings away from the source save.
        args.base = copyfile(args.base, folder / "base.db")

    scenario = None
    if args.season_end:
        sys.path.insert(0, str(ROOT))
        from tools.check_blood_civilization import stage_season_end
        scenario = stage_season_end(args.base)
        print("Season end", scenario, flush=True)

    raw = folder / "trial.json"
    reference = None
    rows = []
    for i in range(args.rounds):
        offset = i % len(arms)
        row = {}
        for arm in arms[offset:] + arms[:offset]:
            subprocess.run([sys.executable, "-u", __file__, "--arm", arm, "--base", str(args.base),
                            "--reference", str(args.reference), "--display", args.display,
                            "--hz", str(args.hz), "--seconds", str(args.seconds), "--output", str(raw)], check=True, timeout=120)
            result, sample = json.loads(raw.read_text())
            if scenario and result["end"]["minute"] < scenario["minute"] + 3:
                raise AssertionError("The moving trace did not cross the season boundary")
            current = result, sample["display"], sample["visible"]
            if reference is None:
                reference = current
            if current != reference:
                changed = [k for k in result if result[k] != reference[0][k]]
                raise AssertionError(f"{arm} replay mismatch in {changed or 'display or visible actors'}")
            if args.display != "simulation" and not sample["visible"]:
                raise AssertionError("No rendered observations")
            if arm == "engine" and not all(sample["calls"][k]["batches"] for k in ("outdoor", "indoor_motion")):
                raise AssertionError("Both native movement paths must execute")
            if arm == "engine" and args.display != "simulation" and not sample["calls"]["view"]["batches"]:
                raise AssertionError("Missing native vertex preparation")
            row[arm] = sample
            print(arm, f"mean {sample['mean_ms']:.3f} ms, p95 {sample['p95_ms']:.3f} ms, "
                  f"over budget {sample['missed']}, wait {sample['wait_ms']:.1f} ms", flush=True)
        rows.append(row)
    keys = ("mean_ms", "p95_ms", "p99_ms", "worst_ms", "wait_ms", "missed", "fps", "worker_ms", "load_ms")
    medians = {arm: {k: median(row[arm][k] for row in rows) for k in keys} for arm in arms}
    return dict(matched=reference[0], display=reference[1], visible=reference[2], season_end=scenario,
                frames=args.hz * args.seconds, hz=args.hz, medians=medians, samples=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=ROOT, help="trusted checkout with a matching DLL")
    parser.add_argument("--base", type=Path, help="closed market fixture to copy for each replay")
    parser.add_argument("--display", choices=("simulation", "1920x1080"), default="1920x1080")
    parser.add_argument("--rounds", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--hz", type=int, choices=(30, 60), default=60)
    parser.add_argument("--seconds", type=int, choices=(8, 16, 30, 60), default=8)
    parser.add_argument("--season-end", action="store_true", help="advance a private copy to three minutes before the next season")
    parser.add_argument("--verify-only", action="store_true",
                        help="compare Python and Blood on disposable copies without display trials")
    parser.add_argument("--verify", action="store_true", help="also compare untimed ticks and database rows")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arm", choices=("python", "previous", "engine"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.reference = args.reference.resolve(strict=True)
    if args.base:
        args.base = args.base.resolve(strict=True)
    if args.output.suffix.lower() != ".json" or (not args.arm and args.output.exists()):
        parser.error("use a new JSON filename")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.verify_only and (not args.base or args.arm or args.reference != ROOT):
        parser.error("--verify-only requires --base in the current checkout")
    if args.arm:
        trial(args)
        return
    with TemporaryDirectory(prefix="worldseed-frames-") as directory:
        if args.verify_only:
            base = copyfile(args.base, Path(directory) / "verify.db")
            report = dict(hz=args.hz, seconds=args.seconds, display="untimed")
            if args.season_end:
                sys.path.insert(0, str(ROOT))
                from tools.check_blood_civilization import stage_season_end
                report["season_end"] = stage_season_end(base)
            report["verification"] = verify(base, args.hz, args.seconds, None, season_end=args.season_end)
        else:
            report = benchmark(args, Path(directory))
        if args.verify and not args.verify_only:
            report["verification"] = verify(args.base, args.hz, args.seconds, report["matched"],
                                            season_end=args.season_end)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(report, output, allow_nan=False, indent=2)
    if not args.verify_only:
        print("Matched gameplay", report["medians"])


if __name__ == "__main__":
    main()
