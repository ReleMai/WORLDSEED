"""Compare fresh wilderness starts with Python and two consecutive Blood prototypes."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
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
REGIONAL_ARMS = ("python", "living", "regional")


def trial(seed, arm, profile=None, regional=False):
    from tools.blood_terrain.living import living_batches
    from tools.blood_terrain.regional import regional_batches
    from tools.blood_terrain.resources import resource_batches
    from worldseed import app

    original = app.Simulation
    prepare = app.ResourceSystem.pre_generate
    generate = app.RegionBlockPlanner._generate
    profiler = cProfile.Profile() if profile else None
    measurements = {}
    verify = arm == "verify"
    latest = arm == "regional" or (verify and regional)

    def resources(system, *args, **kwargs):
        start = perf_counter()
        with ExitStack() as stack:
            if latest:
                stats = stack.enter_context(resource_batches(system, verify))
            if profiler:
                result = profiler.runcall(prepare, system, *args, **kwargs)
            else:
                result = prepare(system, *args, **kwargs)
        if latest:
            measurements["resource_batches"] = stats
            if stats["cells"] != result["generated"] * 1024:
                raise AssertionError("resource benchmark did not batch every new chunk")
        measurements["resources_s"] = perf_counter() - start
        return result

    def initialize(world, *args, **kwargs):
        start = perf_counter()
        stats = None
        with ExitStack() as stack:
            if arm in ("living", "regional", "verify"):
                stats = stack.enter_context(living_batches(world.generator, verify and not regional))
            if latest:
                measurements["regional_batches"] = stack.enter_context(regional_batches(world.generator, verify))
            if profiler and not regional:
                sim = profiler.runcall(original, world, *args, **kwargs)
            else:
                sim = original(world, *args, **kwargs)
        measurements.update(init_s=perf_counter() - start, batches=stats, sim=sim)
        return sim

    with ExitStack() as stack:
        stack.enter_context(patch.object(app, "Simulation", initialize))
        if regional:
            stack.enter_context(patch.object(app.ResourceSystem, "pre_generate", resources))
            if profiler:
                def profile_region(*args, **kwargs):
                    return profiler.runcall(generate, *args, **kwargs)
                stack.enter_context(patch.object(app.RegionBlockPlanner, "_generate", profile_region))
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
    if regional:
        measurements["regional_s"] = stages["region_plans"] / 1000
        if latest and measurements["regional_batches"]["points"] == 0:
            raise AssertionError("no sparse regional terrain requests")
    return dict(output=output, stages_ms=stages, **timing, **measurements)


def run(seed, rounds, verify, regional=False):
    arms = REGIONAL_ARMS if regional else ARMS
    keys = ("resources_s", "regional_s", "init_s", "total_s") if regional else ("init_s", "total_s")
    batches = ("resource_batches", "regional_batches") if regional else ("batches",)
    return compare(seed, rounds, verify, arms, keys, batches, __file__, ("--regional",) if regional else ())


def compare(seed, rounds, verify, arms, keys, batches, script, options=()):
    """Rotate fresh processes and reject any different generated output before reporting."""
    reference = None
    samples = []

    def fresh(arm):
        nonlocal reference
        command = [sys.executable, script, "--trial", arm, "--seed", seed, *options]
        raw = subprocess.check_output(command, text=True, timeout=120)
        result = json.loads(raw)
        output = result.pop("output")
        if reference is None:
            reference = output
        elif output != reference:
            changed = [k for k, v in output["sha256"].items() if reference["sha256"].get(k) != v]
            raise AssertionError(f"{seed} {arm} mismatch in {changed or 'spawn or simulation state'}")
        return result

    # A complete rotation gives each configuration one run in each slot.
    for index in range(rounds):
        offset = index % len(arms)
        row = {}
        for arm in arms[offset:] + arms[:offset]:
            result = row[arm] = fresh(arm)
            split = " ".join(f"{key.removesuffix('_s')} {result[key]:.3f}s" for key in keys)
            print(f"{seed} {index + 1} {arm} {split}", flush=True)
        samples.append(row)

    medians = {arm: {key: median(row[arm][key] for row in samples) for key in keys} for arm in arms}
    report = dict(seed=seed, matched=reference, median_s=medians, samples=samples)
    if verify:
        check = fresh("verify")
        report["verified_batches"] = (check["batches"] if batches == ("batches",)
                                      else {k: check[k] for k in batches})
        print("Untimed verification passed", report["verified_batches"])
    print("Matched all starts", medians)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--rounds", default=3, type=int, choices=range(1, 7))
    parser.add_argument("--verify", action="store_true", help="also compare the selected stage's batches in an extra start")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--regional", action="store_true", help="compare Python, living and regional/resource batches")
    parser.add_argument("--profile", type=Path, help="profile Python and, with --regional, also the new hybrid")
    parser.add_argument("--trial", choices=(*ARMS, "regional", "verify"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.trial:
        print(json.dumps(trial(args.seed, args.trial, regional=args.regional)))
        return
    if args.profile:
        control = trial(args.seed, "python", args.profile, args.regional)
        if args.regional:
            path = args.profile.with_stem(args.profile.stem + "-hybrid")
            result = trial(args.seed, "regional", path, True)
            if result["output"] != control["output"]:
                raise AssertionError("profiled starts differ")
            print(f"Profiled starts matched. Wrote {args.profile} and {path}")
        return
    report = run(args.seed, args.rounds, args.verify, args.regional)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
