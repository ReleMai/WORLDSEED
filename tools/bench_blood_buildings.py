"""Profile building and outdoor worksite placement in real, disposable world starts."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import cProfile
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_blood_living import compare
from tools.bench_blood_settlements import trial as settlement_trial
from tools.blood_terrain.buildings import building_batches
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner


ARMS = ("python", "settlements", "worksites", "buildings")
KEYS = ("outdoor_s", "enclosed_s", "buildings_s", "physical_s", "total_s")


def trial(seed, arm, profile=None):
    timings = dict.fromkeys(KEYS[:3], 0.0)
    counts = {}
    stats = {}
    verify = arm == "verify"
    enabled = arm in ("worksites", "buildings", "verify")
    sync = SettlementPhysicalizationSystem.sync
    profiler = cProfile.Profile() if profile else None

    def measure(key, original):
        counts[key] = 0

        def timed(*args, **kwargs):
            start = perf_counter()
            result = original(*args, **kwargs)
            timings[key + "_s"] += perf_counter() - start
            counts[key] += 1
            return result
        return timed

    def physicalize(system, *args, **kwargs):
        with ExitStack() as stack:
            if enabled:
                batch = stack.enter_context(building_batches(
                    system.skeleton_planner, system.world.generator.sample_batch,
                    verify, facades=arm != "worksites"))
            if profiler:
                result = profiler.runcall(sync, system, *args, **kwargs)
            else:
                result = sync(system, *args, **kwargs)
            if enabled:
                stats.update(batch)
        return result

    with ExitStack() as stack:
        for key, name in (("outdoor", "_plan_open_worksite"), ("enclosed", "_plan_building"),
                          ("buildings", "_generate_buildings")):
            method = getattr(SettlementSkeletonPlanner, name)
            stack.enter_context(patch.object(SettlementSkeletonPlanner, name, measure(key, method)))
        stack.enter_context(patch.object(SettlementPhysicalizationSystem, "sync", physicalize))
        result = settlement_trial(seed, "settlements" if enabled else arm)

    if profiler:
        profile.parent.mkdir(parents=True, exist_ok=True)
        profiler.dump_stats(str(profile.with_stem(f"{profile.stem}-{arm}")))
    if enabled and counts["outdoor"] and not stats["worksites"]:
        raise AssertionError("no native worksite batches")
    if arm in ("buildings", "verify") and counts["enclosed"] and not stats["paths"]:
        raise AssertionError("no native facade searches")
    result["output"]["placement_calls"] = counts
    return dict(result, **timings, placement_batches=stats)


def replay_frontages(seed, rounds):
    """Isolate the Blood path query from Python's incremental street index."""
    from statistics import median
    from tools.blood_terrain.worker import terrain_worker

    cases = []
    original = SettlementSkeletonPlanner._facade_frontages

    def capture(planner, starts, roads, parcel, footprint):
        points = tuple(starts)
        if points:
            # Later buildings add streets. Preserve exactly the roads known
            # when this building searched for an entrance.
            cases.append((planner, points, roads.copy(), parcel.copy(), footprint.copy()))
        return original(planner, iter(points), roads, parcel, footprint)

    with patch.object(SettlementSkeletonPlanner, "_facade_frontages", capture):
        trial(seed, "settlements")
    if not cases:
        raise ValueError("this seed has no doorway queries to replay")

    def run():
        return [list(p._facade_frontages(iter(starts), roads, parcel, footprint))
                for p, starts, roads, parcel, footprint in cases]

    expected = run()
    times = {"python": [], "blood": []}
    planners = dict.fromkeys(row[0] for row in cases)
    path_count = sum(map(len, expected))
    with terrain_worker() as client:
        for i in range(rounds):
            for name in (("python", "blood") if i % 2 == 0 else ("blood", "python")):
                with ExitStack() as stack:
                    if name == "blood":
                        batches = [stack.enter_context(building_batches(p, client)) for p in planners]
                    then = perf_counter()
                    actual = run()
                    times[name].append(perf_counter() - then)
                if actual != expected:
                    raise AssertionError(f"{name} doorway replay differed")
                if name == "blood" and sum(s["paths"] for s in batches) != path_count:
                    raise AssertionError("replay did not use Blood for all paths")
    return dict(seed=seed, batches=len(cases), paths=path_count,
                median_s={name: median(values) for name, values in times.items()}, samples=times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--rounds", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--verify", action="store_true", help="check each new batch against Python in an extra start")
    parser.add_argument("--replay-frontages", action="store_true", help="time the same doorway queries with fixed roads")
    parser.add_argument("--profile", type=Path, help="write one settlement sync profile per configuration")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--trial", choices=(*ARMS, "verify"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.trial:
        print(json.dumps(trial(args.seed, args.trial, args.profile)))
        return
    if args.profile:
        reference = trial(args.seed, "python", args.profile)["output"]
        for arm in ARMS[1:]:
            if trial(args.seed, arm, args.profile)["output"] != reference:
                raise AssertionError(f"profiled {arm} start differs")
        print("Matched all profiled starts")
        return
    if args.replay_frontages:
        report = replay_frontages(args.seed, args.rounds)
        print(json.dumps(report))
    else:
        report = compare(args.seed, args.rounds, args.verify, ARMS, KEYS, ("placement_batches",), __file__)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
