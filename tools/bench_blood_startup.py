"""Time real, disposable wilderness starts, including a new worker on each hybrid run."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from functools import partial
import gc
import json
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.blood_terrain.generation import BatchedGenerator, MeasuredHydrology
from tools.blood_terrain.worker import terrain_worker
from worldseed.world.world import World


class _StartupWorld(World):
    def pre_generate(self, center, radius_chunks, *args, **kwargs):
        from worldseed.app import _pregen_bounds

        x0, y0, x1, y1 = _pregen_bounds(center, radius_chunks)
        # The normal 7x7 start fits a single dense request plus shoreline probes.
        self.generator.prepare(x0 - 2, y0 - 2, x1 - x0 + 5, y1 - y0 + 5, 1)
        return super().pre_generate(center, radius_chunks, *args, **kwargs)


def _start(seed: str, hybrid: bool):
    from tools.market_trace import authority
    from worldseed import app

    gc.collect()
    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        selection = app.StartSelection(Path(directory) / "trial.db", True, "Trial",
                                       seed.encode().hex(), "Benchmark", "wilderness")
        phases = {}

        def progress(phase, fraction, detail):
            phases.setdefault(phase, perf_counter() - started)

        started = perf_counter()
        if hybrid:
            sample = stack.enter_context(terrain_worker())
            stack.enter_context(patch.object(app, "WorldGenerator", partial(BatchedGenerator, sample=sample)))
            stack.enter_context(patch.object(app, "HydrologyGenerator", MeasuredHydrology))
            stack.enter_context(patch.object(app, "World", _StartupWorld))
        ready = perf_counter()
        ctx = app._load_context(selection, progress=progress)
        finished = perf_counter()
        stack.callback(ctx.db.close)
        # Compare complete generated rows outside the timer. Keep database IDs
        # and real-time metadata out of the deterministic gameplay comparison.
        rows = {}
        for table in ("generated_hydrology_domains", "generated_surface_chunks_v2",
                      "generated_resource_chunks", "generated_regional_plans",
                      "generated_settlement_plans", "generated_route_plans",
                      "generated_local_paths", "physical_plan_deltas", "tile_deltas"):
            rows[table] = sorted(tuple(row) for row in ctx.db.connection.execute(f"SELECT * FROM {table}"))
        if not all(rows[k] for k in ("generated_hydrology_domains", "generated_surface_chunks_v2",
                                    "generated_resource_chunks")):
            raise ValueError("incomplete world preparation")
        if hybrid and ctx.world.generator.cells == 0:
            raise ValueError("no Blood samples requested")
        output = {
            "spawn": [ctx.sim.player_pos.x, ctx.sim.player_pos.y, ctx.sim.player_pos.z],
            "state_sha256": authority(ctx.sim), "rows": rows,
        }
        return output, {"total_s": finished - started, "setup_s": ready - started, "phase_start_s": phases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default="worldseed")
    parser.add_argument("--pairs", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    expected = None
    samples = []
    for i in range(args.pairs):
        row = {}
        for hybrid in ((True, False) if i % 2 else (False, True)):
            name = "blood" if hybrid else "python"
            actual, timings = _start(args.seed, hybrid)
            if expected is None:
                expected = actual
            if actual != expected:
                different = [k for k in actual["rows"] if actual["rows"][k] != expected["rows"][k]]
                raise ValueError(f"Startup mismatch in {name} trial {i + 1}: {different or 'spawn or state'}")
            row[name] = timings
            print(f"Pair {i + 1} {name} {timings['total_s']:.3f}s including setup {timings['setup_s']:.3f}s")
        samples.append(row)
    medians = {name: median(r[name]["total_s"] for r in samples) for name in ("python", "blood")}
    report = {
        "seed": args.seed, "spawn": expected["spawn"], "state_sha256": expected["state_sha256"],
        "matching_rows": {k: len(rows) for k, rows in expected["rows"].items()},
        "median_s": medians, "samples": samples,
    }
    print(f"Matched all starts. Median {medians['python']:.3f}s -> {medians['blood']:.3f}s")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
