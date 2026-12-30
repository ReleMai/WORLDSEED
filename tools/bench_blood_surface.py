"""Compare Python, regional Blood, and regional + surface and spawn wilderness starts."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import cProfile
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_blood_living import compare, trial as regional_trial
from tools.bench_blood_startup import _StartupWorld
from worldseed.world.world import World


ARMS = ("python", "regional", "cover", "surface")
KEYS = ("spawn_s", "repair_s", "surface_s", "wilderness_s", "resources_s", "init_s", "total_s")


def trial(seed, arm, profile=None):
    from tools.blood_terrain.spawn import find_spawn
    from tools.blood_terrain.surface import surface_batches
    from worldseed import app
    from worldseed.systems import wilderness_start

    search = app._find_spawn
    repair = app._relocate_spawn_after_hydrology
    settle = wilderness_start.wilderness_start
    world_type = World if arm == "python" else _StartupWorld
    prepare = world_type.pre_generate
    latest = arm in ("surface", "verify")
    verify = arm == "verify"
    metrics, positions = {}, {}
    trace = sha256()
    chunks = 0

    def timed(name, fn, *args, **kwargs):
        profiler = cProfile.Profile() if profile else None
        start = perf_counter()
        if profiler:
            result = profiler.runcall(fn, *args, **kwargs)
        else:
            result = fn(*args, **kwargs)
        metrics[name + "_s"] = perf_counter() - start
        if profiler:
            profile.parent.mkdir(parents=True, exist_ok=True)
            profiler.dump_stats(str(profile.with_stem(f"{profile.stem}-{arm}-{name}")))
        if name != "surface":
            positions[name] = (result.x, result.y, result.z)
        return result

    def select(world, origin, resources):
        gen = world.generator
        if latest or arm == "cover":
            metrics["surface_batches"] = stack.enter_context(surface_batches(gen, verify))
        generate = gen.generate_chunk

        def record(key):
            # Include provisional chunks discarded when hydrology attaches.
            nonlocal chunks
            chunk = generate(key)
            trace.update(repr((key, gen.hydrology is not None)).encode())
            trace.update(chunk.terrain)
            chunks += 1
            return chunk

        stack.enter_context(patch.object(gen, "generate_chunk", record))
        if latest:
            metrics["spawn_batches"] = {}
            return timed("spawn", find_spawn, world, origin, resources, metrics["spawn_batches"], verify)
        return timed("spawn", search, world, origin, resources)

    with ExitStack() as stack:
        stack.enter_context(patch.object(app, "_find_spawn", select))
        stack.enter_context(patch.object(app, "_relocate_spawn_after_hydrology",
                                         lambda *a, **kw: timed("repair", repair, *a, **kw)))
        stack.enter_context(patch.object(wilderness_start, "wilderness_start",
                                         lambda *a, **kw: timed("wilderness", settle, *a, **kw)))
        stack.enter_context(patch.object(world_type, "pre_generate",
                                         lambda *a, **kw: timed("surface", prepare, *a, **kw)))
        result = regional_trial(seed, "python" if arm == "python" else "regional", regional=True)
    if latest:
        stats = metrics["surface_batches"]
        if not (stats["native"] and 0 < stats["drained_chunks"] < stats["chunks"]
                and metrics["spawn_batches"]["candidates"]):
            raise AssertionError("missing surface or spawn batches")
    output = result["output"]
    output["positions"] = positions
    output["counts"]["chunk_trace"] = chunks
    output["sha256"]["chunk_trace"] = trace.hexdigest()
    return dict(result, **metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--rounds", type=int, default=4, choices=range(1, 9))
    parser.add_argument("--verify", action="store_true", help="extra start checking chunks and spawn audits")
    parser.add_argument("--profile", type=Path, help="write separate call profiles per stage and configuration")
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
        print("All profiled starts matched")
        return
    report = compare(args.seed, args.rounds, args.verify, ARMS, KEYS,
                     ("surface_batches", "spawn_batches"), __file__)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
