"""Rotate disposable wilderness starts through the previous and current Blood engines."""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
import cProfile
from functools import partial
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import bench_blood_buildings as previous, bench_blood_startup
from tools.bench_blood_living import compare
from tools.blood_terrain import living, settlements, surface
from tools.blood_terrain.construction import construction_batches
from tools.blood_terrain.entities import entity_batches
from tools.blood_terrain.nature import nature_creation
from worldseed import app
from worldseed.systems.ecology import EcologySystem
from worldseed.world.topography import RELIEF_RADIUS

ARMS = ("python", "buildings", "environment", "engine")
KEYS = ("buildings_s", "physical_s", "ecology_s", "init_s", "total_s")


def trial(seed, arm, profile=None):
    detailed = arm in ("environment", "engine", "verify")
    full = arm in ("engine", "verify")
    verify = arm == "verify"
    baseline = previous.building_batches
    initialize = app.Simulation
    materialize = EcologySystem.materialize_near
    profiler = cProfile.Profile() if profile else None
    batches = {"construction": {}, "entities": {}, "nature": {}}
    native_worker = bench_blood_startup.terrain_worker

    @contextmanager
    def worker():
        with native_worker() as client, nature_creation(client, verify) as stats:
            batches["nature"] = stats
            yield client
    elapsed = 0.0

    @contextmanager
    def construction(planner, client, check=False, **kwargs):
        with baseline(planner, client, check, **kwargs) as stats, construction_batches(planner, client, verify) as layout:
            batches["construction"] = layout
            yield stats

    def ecology(*args, **kwargs):
        nonlocal elapsed
        start = perf_counter()
        result = materialize(*args, **kwargs)
        elapsed += perf_counter() - start
        return result

    def simulation(world, *args, **kwargs):
        with ExitStack() as scope:
            if full:
                batches["entities"] = scope.enter_context(entity_batches(world.generator, verify))
            if profiler:
                return profiler.runcall(initialize, world, *args, **kwargs)
            return initialize(world, *args, **kwargs)

    with ExitStack() as stack:
        stack.enter_context(patch.object(app, "Simulation", simulation))
        stack.enter_context(patch.object(EcologySystem, "materialize_near", ecology))
        if detailed:
            stack.enter_context(patch.object(settlements, "SiteSampler", settlements.DetailedSiteSampler))
            project = surface.surface_batches
            stack.enter_context(patch.object(surface, "surface_batches",
                                             lambda gen, check: project(gen, verify or check, detailed=True)))
            stack.enter_context(patch.object(living, "chunk_batches",
                                             partial(living.chunk_batches, margin=RELIEF_RADIUS)))
        if full:
            stack.enter_context(patch.object(previous, "building_batches", construction))
            stack.enter_context(patch.object(bench_blood_startup, "terrain_worker", worker))
        if verify:
            # The settlement verifier replays every search with Python and
            # checks both cost grids independently of the batched sampler.
            settlement = previous.settlement_trial
            stack.enter_context(patch.object(previous, "settlement_trial",
                                             lambda seed, arm: settlement(seed, "verify")))
        result = previous.trial(seed, "python" if arm == "python" else "verify" if verify else "buildings")
    if profiler:
        profile.parent.mkdir(parents=True, exist_ok=True)
        profiler.dump_stats(str(profile.with_stem(f"{profile.stem}-{arm}")))
    if full:
        if not batches["nature"]["hydrology"] or batches["nature"]["errors"]:
            raise AssertionError(f"Missing native watershed or worker error: {batches['nature']}")
        if not batches["entities"]["batches"]:
            raise AssertionError("no native ecology survey")
        if result["output"]["placement_calls"]["enclosed"] and not batches["construction"]["batches"]:
            raise AssertionError("no native construction")
    return dict(result, **batches, ecology_s=elapsed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--rounds", type=int, choices=range(1, 9), default=4)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--paired", action="store_true", help="Rotate just stock Python and the current preview.")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--trial", choices=(*ARMS, "verify"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.trial:
        print(json.dumps(trial(args.seed, args.trial, args.profile)))
        return
    if args.profile:
        old = trial(args.seed, "buildings", args.profile)
        new = trial(args.seed, "engine", args.profile)
        if old["output"] != new["output"]:
            raise AssertionError("profiled worlds differ")
        print("Matched both profiled starts")
        return
    arms = ("python", "engine") if args.paired else ARMS
    report = compare(args.seed, args.rounds, args.verify, arms, KEYS,
                     ("construction", "entities", "road_batches", "batches", "surface_batches", "nature"), __file__)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
