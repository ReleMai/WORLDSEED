"""Compare cold WORLDSEED generation with Python and an isolated, warm Blood sampler."""
from __future__ import annotations

import argparse
import gc
from hashlib import sha256
import json
from pathlib import Path
import platform
from statistics import median
import sys
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_worldgen import SEED, benchmark_keys
from tools.blood_terrain.generation import BatchedGenerator, MeasuredHydrology
from tools.blood_terrain.worker import LIBRARY, terrain_worker
from worldseed.config import CHUNK_SIZE, DATA_DIR, WORLDGEN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import ChunkKey, WorldPos, chunk_origin
from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import audit_domain, audit_window_seams


def _verified_sampler(sample, reference):
    """Examine every returned field during warm-up, even those a terrain rule ignores."""
    def checked(gen, *args):
        grid = sample(gen, *args)
        for row in range(grid.height):
            y = grid.y + grid.step * row
            for col in range(grid.width):
                x = grid.x + grid.step * col
                pos = WorldPos(x, y)
                expected = reference.landform_at(pos), reference.climate_at(pos), reference.sample_fields(pos)
                result = grid.land(x, y), grid.climate(x, y), grid.fields(x, y)
                if result != expected:
                    raise ValueError(f"field mismatch at {pos}: {result!r} vs {expected!r}")
        return grid
    return checked


def _run(registry, case, seed, sample):
    gc.collect()
    if sample is None:
        gen = WorldGenerator(seed, registry, version=WORLDGEN_VERSION)
    else:
        gen = BatchedGenerator(seed, registry, WORLDGEN_VERSION, sample)
    planner = MeasuredHydrology(gen)
    domains, chunks = (), []
    timings = {}
    start = perf_counter_ns()
    if case == "chunks":
        # Same order and seed as bench_worldgen. Include the two-cell shore stencil.
        for key in benchmark_keys():
            if sample is not None:
                origin = chunk_origin(key)
                gen.prepare(origin.x - 2, origin.y - 2, CHUNK_SIZE + 4, CHUNK_SIZE + 4, 1)
            chunks.append(gen.generate_chunk(key))
    else:
        if case == "domain":
            domains = (planner.generate(0, 0),)
        else:
            domains = planner.prepare_window(-1, 0, -1, 0, persist=False)
        timings["hydrology"] = (perf_counter_ns() - start) / 1e6
        timings["sampling_with_runoff"] = planner.sampling_ms
        if case == "region":
            gen.attach_hydrology(planner)
            if sample is not None:
                gen.prepare(-CHUNK_SIZE - 2, -CHUNK_SIZE - 2, 2 * CHUNK_SIZE + 4, 2 * CHUNK_SIZE + 4, 1)
            for y in (-1, 0):
                for x in (-1, 0):
                    chunks.append(gen.generate_chunk(ChunkKey(x, y)))
    timings["total"] = (perf_counter_ns() - start) / 1e6
    if sample is not None:
        timings.update(batches=gen.batch_ns / 1e6, dll=gen.dll_ns / 1e6)

    # These method caches hold strong references to earlier generators. Release
    # them between cold trials in this benchmark process, outside the timer.
    for method in (gen.climate_v8._node, gen.coast_v8._sample_cached, gen.topography_v8.sample_xy,
                   gen.caves._entrance_for_cell, planner._channel_paths, planner._oxbow_geometry):
        method.cache_clear()
    return (domains, chunks), timings, getattr(gen, "cells", 0)


def measure(registry, case, sample, pairs):
    seed = SEED if case == "chunks" else b"worldseed"
    reference = WorldGenerator(seed, registry, version=WORLDGEN_VERSION)
    expected, _, cells = _run(registry, case, seed, _verified_sampler(sample, reference))
    domains, chunks = expected
    issues = audit_window_seams(domains)
    for domain in domains:
        issues.extend(audit_domain(domain))
    if issues:
        raise ValueError(f"{case} audit failed: {issues}")
    del reference
    stats = []
    for i in range(pairs + 1):
        # Discard one additional pair at normal speed following the field audit.
        order = (None, sample) if i % 2 else (sample, None)
        row = {}
        for backend in order:
            name = "python" if backend is None else "blood"
            result, ms, submitted = _run(registry, case, seed, backend)
            if result != expected or (backend is not None and submitted != cells):
                raise ValueError(f"{case} output mismatch, {name} trial {i}")
            row[name] = ms
        if i:
            stats.append(row)
    medians = {
        key: {stage: median(row[key][stage] for row in stats) for stage in stages}
        for key, stages in stats[0].items()
    }
    saved = [row["python"]["total"] - row["blood"]["total"] for row in stats]
    return {
        "case": case, "seed": seed.decode(), "verified_grid_cells": cells,
        "fingerprints": [domain.fingerprint for domain in domains],
        "chunks": len(chunks),
        "terrain_sha256": sha256(b"".join(c.terrain.tobytes() for c in chunks)).hexdigest() if chunks else None,
        "median_ms": medians, "paired_saving_ms": median(saved), "faster_pairs": sum(d > 0 for d in saved),
        "samples_ms": stats,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=("domain", "region", "chunks", "all"), default="all")
    parser.add_argument("--pairs", type=int, choices=range(1, 13), default=6)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not LIBRARY.is_file():
        parser.error("Build the Windows terrain DLL first. See docs/handoffs/BLOOD_TERRAIN.md")
    registry = ContentRegistry.load(DATA_DIR)
    cases = ("domain", "region", "chunks") if args.case == "all" else (args.case,)
    results = []
    start = perf_counter_ns()
    with terrain_worker() as sample:
        startup = (perf_counter_ns() - start) / 1e6
        print(f"Worker startup {startup:.2f} ms. {args.pairs} measured pairs per case.")
        for case in cases:
            print(f"Checking every {case} sample and timing fresh generation...")
            result = measure(registry, case, sample, args.pairs)
            results.append(result)
            timings = result["median_ms"]
            before, after = timings["python"]["total"], timings["blood"]["total"]
            print(f"{case} matched. Median {before:.2f} -> {after:.2f} ms "
                  f"({before / after:.2f}x, {100 * (1 - after / before):.1f}% less time)")
    if args.output:
        report = {
            "platform": platform.platform(), "processor": platform.processor(),
            "python": platform.python_version(), "worldgen": WORLDGEN_VERSION,
            "dll_sha256": sha256(LIBRARY.read_bytes()).hexdigest(),
            "worker_startup_ms": startup, "pairs": args.pairs, "cases": results,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
