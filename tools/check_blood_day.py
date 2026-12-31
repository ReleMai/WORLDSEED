"""Compare an in-game day on two disposable market copies, including midnight."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_market import _copy, _prepare
from tools.blood_terrain.play import live_simulation
from tools.market_trace import authority, digest
from tools.soak_matrix import invariants


def _tables(sim):
    db = sim.world.delta_source.connection
    return {table: digest(repr(sorted(tuple(row) for row in db.execute(f"SELECT * FROM {table}"))))
            for table in ("generated_surface_chunks_v2", "generated_resource_chunks",
                          "physical_plan_deltas", "tile_deltas")}


def compare(base, duration=24):
    hours, fleet = [], []
    for mode in ("python", "verify"):
        with _copy(base, False) as (sim, _):
            initial = authority(sim)
            with live_simulation(sim, verify=True) if mode == "verify" else nullcontext() as calls:
                start = sim.clock.minute
                if initial != authority(sim):
                    raise AssertionError(f"{mode} setup mutated the loaded game")
                for hour in range(duration+1):
                    if hour:
                        sim._advance_time(60)
                    minute = start + hour * 60
                    if sim.clock.minute != minute:
                        raise AssertionError(f"Clock error at hour {hour}")
                    errors = invariants(sim)
                    if errors:
                        raise AssertionError(f"{mode} at minute {minute}: {errors}")
                    row = minute, authority(sim)
                    if mode == "python":
                        hours.append(row)
                        ships = sim.state.merchant_ships.values()
                        fleet.append(dict(hour=hour, hulls=len(ships),
                                          underway=sum(bool(s.destination) for s in ships),
                                          deliveries=sum(s.deliveries for s in ships),
                                          earned=sum(s.fees for s in ships)))
                    elif row != hours[hour]:
                        raise AssertionError(f"State mismatch at hour {hour}: {hours[hour]} vs {row}")
                    print(mode, hour, *row, flush=True)
                if mode == "python":
                    tables = _tables(sim)
                elif _tables(sim) != tables:
                    raise AssertionError("Prepared rows or player edits differ")
    if any(stage["errors"] for stage in calls.values()):
        raise AssertionError(f"Worker failure: {calls}")
    for name in ("labor", "nature", "society", "spatial", "execution", "decisions", "indoor_motion", "outdoor"):
        data = calls[name]
        if not data["batches"] or data["verified"] != data["batches"]:
            raise AssertionError(f"Incomplete {name} checks: {data}")
    return dict(hours=hours, tables=tables, calls=calls, fleet=fleet)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=int, choices=(24, 48, 72), default=24)
    parser.add_argument("--base", type=Path, help="optional closed market checkpoint")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".json" or args.output.exists():
        parser.error("choose a new JSON file")
    with TemporaryDirectory(prefix="worldseed-day-") as folder:
        base = Path(folder) / "market.db"
        if args.base:
            copyfile(args.base, base)
        else:
            _prepare(base)
        report = compare(base, args.hours)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, allow_nan=False, indent=2)
    print(f"Matched {args.hours} hours, initial state and four database tables.")


if __name__ == "__main__":
    main()
