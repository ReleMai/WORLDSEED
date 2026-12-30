"""Compare Python and a warm Blood worker on fresh, non-persisted hydrology plans."""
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

from tools.blood_flow.worker import LIBRARY, flow_worker
from worldseed.config import DATA_DIR, HYDROLOGY_VERSION, WORLDGEN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.world.generator import WorldGenerator
from worldseed.world.hydrology import HydrologyGenerator, audit_domain, audit_window_seams


class TimedHydrology(HydrologyGenerator):
    """Only override the two stages under observation, in this tool alone."""

    def __init__(self, generator, version, worker):
        super().__init__(generator, version=version)
        self.worker = worker
        self.ms = {}

    def _sample_grid(self, *args):
        start = perf_counter_ns()
        result = super()._sample_grid(*args)
        self.ms["sampling"] = (perf_counter_ns() - start) / 1e6
        return result

    def _assign_flow(self, elevation, filled, parent, width, height, ox, oy):
        start = perf_counter_ns()
        if self.worker is None:
            flow = super()._assign_flow(elevation, filled, parent, width, height, ox, oy)
        else:
            flow, native_ns = self.worker(elevation, filled, parent, width, height)
            self.ms["dll_call"] = native_ns / 1e6
        self.ms["flow"] = (perf_counter_ns() - start) / 1e6
        # Slicing the joint plan can hide mismatches beyond a domain's edges.
        self.full_flow = flow
        return flow


def _generate(registry, seed, worldgen, hydrology, joint, worker):
    gc.collect()  # Retire previous generators and their self-referencing field caches.
    generator = WorldGenerator(seed.encode(), registry, version=worldgen)
    planner = TimedHydrology(generator, hydrology, worker)
    start = perf_counter_ns()
    if joint:
        domains = planner.prepare_window(-1, 0, -1, 0, persist=False)
    else:
        domains = (planner.generate(0, 0),)
    planner.ms["total"] = (perf_counter_ns() - start) / 1e6
    return planner.full_flow, domains, planner.ms


def compare(registry, worker, pairs, seed, worldgen, hydrology, joint):
    samples = []
    expected = None
    for i in range(pairs + 1):  # Discard one warm-up pair, including the first DLL call.
        order = (None, worker) if i % 2 else (worker, None)
        results = {}
        for backend in order:
            key = "python" if backend is None else "blood"
            results[key] = _generate(registry, seed, worldgen, hydrology, joint, backend)
        flow, domains, python_ms = results["python"]
        candidate, generated, blood_ms = results["blood"]
        if flow != candidate or domains != generated:
            raise ValueError(f"Blood result differs for {seed} v{worldgen}/{hydrology}, pair {i}")
        fingerprints = [d.fingerprint for d in domains]
        if expected is None:
            issues = audit_window_seams(domains)
            for domain in domains:
                issues.extend(audit_domain(domain))
            if issues:
                raise ValueError(f"Hydrology audit failed for {seed}: {issues}")
            expected = fingerprints
        elif fingerprints != expected:
            raise ValueError(f"Hydrology changed between pairs for {seed}")
        if i:
            samples.append({"python": python_ms, "blood": blood_ms})

    medians = {
        backend: {stage: median(s[backend][stage] for s in samples) for stage in timings}
        for backend, timings in samples[0].items()
    }
    return {
        "seed": seed, "worldgen": worldgen, "hydrology": hydrology,
        "joint": joint, "cells": len(flow), "fingerprints": expected,
        "median_ms": medians, "samples_ms": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=int, default=6, choices=range(1, 21))
    parser.add_argument("--output", type=Path, help="Write timings and fingerprints to JSON")
    args = parser.parse_args()
    if not LIBRARY.is_file():
        parser.error("Build the Blood flow DLL first. See docs/handoffs/BLOOD_FLOW.md")
    registry = ContentRegistry.load(DATA_DIR)
    cases = [
        ("blood", 7, 1, False),
        ("worldseed", 8, 2, False),
        ("worldseed", WORLDGEN_VERSION, HYDROLOGY_VERSION, False),
        ("worldseed", WORLDGEN_VERSION, HYDROLOGY_VERSION, True),
    ]
    rows = []
    start = perf_counter_ns()
    with flow_worker() as worker:
        startup = (perf_counter_ns() - start) / 1e6
        print(f"Worker startup {startup:.2f} ms. Medians of {args.pairs} measured pairs per case.")
        for case in cases:
            row = compare(registry, worker, args.pairs, *case)
            rows.append(row)
            py, native = row["median_ms"]["python"], row["median_ms"]["blood"]
            print(f"{row['seed']} v{row['worldgen']}/{row['hydrology']} {row['cells']} cells, parity OK. "
                  f"Flow {py['flow']:.3f} -> {native['flow']:.3f} ms (DLL {native['dll_call']:.3f} ms), "
                  f"total {py['total']:.2f} -> {native['total']:.2f} ms")
    if args.output:
        report = {
            "platform": platform.platform(), "python": platform.python_version(),
            "processor": platform.processor(), "dll_sha256": sha256(LIBRARY.read_bytes()).hexdigest(),
            "worker_startup_ms": startup, "pairs": args.pairs, "cases": rows,
        }
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
