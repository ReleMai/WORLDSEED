"""Compare fresh wilderness starts with Python, terrain-only and terrain plus living batches."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import cProfile
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_blood_startup import _start


ARMS = ("python", "terrain", "living")


def trial(seed, arm, profile=None):
    from tools.blood_terrain.living import living_batches
    from worldseed import app

    original = app.Simulation
    profiler = cProfile.Profile() if profile else None
    measurements = {}

    def initialize(world, *args, **kwargs):
        start = perf_counter()
        context = (living_batches(world.generator, verify=arm == "verify")
                   if arm in ("living", "verify") else nullcontext())
        with context as stats:
            if profiler:
                sim = profiler.runcall(original, world, *args, **kwargs)
            else:
                sim = original(world, *args, **kwargs)
        measurements.update(init_s=perf_counter() - start, batches=stats, sim=sim)
        return sim

    with patch.object(app, "Simulation", initialize):
        output, timing = _start(seed, arm != "python")
    if profiler:
        profile.parent.mkdir(parents=True, exist_ok=True)
        profiler.dump_stats(str(profile))

    # The timer has stopped. Compare all sorted SQL fields, including BLOBs, and the
    # actual local projection, which need not be identical to a cached route plan.
    sim = measurements.pop("sim")
    physical = sim.settlement_physicalization
    rows = output.pop("rows")
    rows["cells"] = physical.cells()
    rows["route_segments"] = physical.route_segments()
    output["counts"] = {k: len(v) for k, v in rows.items()}
    output["sha256"] = {k: sha256(repr(v).encode()).hexdigest() for k, v in rows.items()}
    stages = {}
    for line in sim.debug.path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        if event["kind"] == "stage":
            key = event["name"]
            stages[key] = stages.get(key, 0) + event["elapsed_ms"]
    return dict(output=output, stages_ms=stages, **timing, **measurements)


def run(seed, rounds, verify):
    reference = None
    samples = []

    def fresh(arm):
        nonlocal reference
        raw = subprocess.check_output([sys.executable, __file__, "--trial", arm, "--seed", seed],
                                      text=True, timeout=120)
        result = json.loads(raw)
        output = result.pop("output")
        if reference is None:
            reference = output
        elif output != reference:
            changed = [k for k, v in output["sha256"].items() if reference["sha256"].get(k) != v]
            raise AssertionError(f"{seed} {arm} mismatch in {changed or 'spawn or simulation state'}")
        return result

    # Rotate the first arm so each configuration runs once in each slot every three rounds.
    for index in range(rounds):
        offset = index % len(ARMS)
        row = {}
        for arm in ARMS[offset:] + ARMS[:offset]:
            result = row[arm] = fresh(arm)
            print(f"{seed} {index + 1} {arm} init {result['init_s']:.3f}s total {result['total_s']:.3f}s")
        samples.append(row)

    medians = {arm: {key: median(row[arm][key] for row in samples) for key in ("init_s", "total_s")}
               for arm in ARMS}
    report = dict(seed=seed, matched=reference, median_s=medians, samples=samples)
    if verify:
        report["verified_batches"] = fresh("verify")["batches"]
        print("Untimed verification passed", report["verified_batches"])
    print("Matched all starts", medians)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--rounds", default=3, type=int, choices=range(1, 7))
    parser.add_argument("--verify", action="store_true", help="also check each native read and chunk in an extra start")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--profile", type=Path, help="instead profile the Python simulation constructor once")
    parser.add_argument("--trial", choices=(*ARMS, "verify"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.trial:
        print(json.dumps(trial(args.seed, args.trial)))
        return
    if args.profile:
        trial(args.seed, "python", args.profile)
        return
    report = run(args.seed, args.rounds, args.verify)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
