"""Replay one or more seasons from a closed, disposable market checkpoint."""
from __future__ import annotations

import argparse
from contextlib import nullcontext
import json
from pathlib import Path
from shutil import copyfile
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.bench_market import _copy, _prepare
from tools.blood_terrain.play import live_simulation
from tools.check_blood_day import _tables
from tools.market_trace import authority
from tools.soak_matrix import invariants
from worldseed.persistence.validation import validate_sim_state

SYSTEMS = ("markets", "industry", "husbandry", "kinship")


def stage_season_end(path):
    """Prepare only the benchmark's private copy. Cross midnight in the moving trace."""
    from tools.market_fixture import load_market
    from worldseed import app
    from worldseed.systems.cultivation import in_season, sow
    from worldseed.systems.state import pos_key

    ctx = load_market(path)
    try:
        sim = ctx.sim
        delta = (30*1440 - 3 - sim.clock.minute) % (30*1440)
        if delta:
            # Safe mode keeps the absent player's vitals unchanged. The
            # following live movement still runs the full season boundary.
            sim.advance_offline(delta, policy="safe")
        # Stage a peaceful street after this night's encounter. Otherwise
        # combat intentionally pauses the simulation before the hour changes.
        sim.state.last_monster_night = sim.clock.minute // 1440
        planted = 0
        for uid in sim.settlement_physicalization.active_settlement_ids:
            town = sim.state.settlements[uid]
            seeds = [c for c in sim.registry.crops.values()
                     if in_season(c, sim.clock.minute) and town.stocks.get(c.seed_item, 0)]
            # Capitals without farm parcels get a test garden on nearby open
            # ground. Only already-prepared soil and actual market seed qualify.
            prepared = sim.settlement_physicalization
            for dy in range(-24, 25):
                if not seeds or planted >= 50:
                    break
                for dx in range(-24, 25):
                    if not seeds or planted >= 50:
                        break
                    point = sim.player_pos.moved(dx, dy)
                    key = pos_key(point.x, point.y, point.z)
                    if (key in sim.state.crops or key in sim.state.structures or key in sim.state.containers
                            or prepared.cell_at(point) or prepared.shell_at(point)):
                        continue
                    tile = sim.world.prepared_tile_at(point)
                    if (not tile or "soil" not in tile.terrain.tags
                            or sim.resources.prepared_feature_at(point, sim.clock.minute)):
                        continue
                    crop = seeds[planted % len(seeds)]
                    sim.world.set_terrain(point, "core:tilled_soil")
                    town.stocks[crop.seed_item] -= 1
                    sow(sim.state, crop, point, sim.clock.minute, crops=sim.registry.crops)
                    planted += 1
                    if not town.stocks[crop.seed_item]:
                        seeds.remove(crop)
        app._save(ctx, backup=False)
        return dict(minute=sim.clock.minute, crops=len(sim.state.crops), sown=planted,
                    households=len(sim.state.households), settlements=len(sim.state.settlements),
                    npcs=len(sim.state.npcs), cohorts=len(sim.state.cohorts))
    finally:
        ctx.db.close()


def check(base, seasons):
    expected = []
    times = {}
    for mode in ("python", "verify"):
        with _copy(base, False) as (sim, _):
            times[mode] = []
            start = authority(sim)
            with live_simulation(sim, verify=True) if mode == "verify" else nullcontext() as calls:
                if authority(sim) != start:
                    raise AssertionError("Entering the worker changed the game")
                for i in range(seasons+1):
                    if i:
                        begin = perf_counter()
                        summary = sim.advance_offline(30*1440, policy="full")
                        times[mode].append(round(perf_counter()-begin, 4))
                        if summary['days'] != 30 or summary['months'] != 1:
                            raise AssertionError(summary)
                    errors = invariants(sim) + validate_sim_state(sim.state.to_dict())
                    if errors:
                        raise AssertionError((mode, i, errors[:10]))
                    row = (sim.clock.minute, authority(sim), _tables(sim))
                    print(mode, i, row[0], row[1], flush=True)
                    if mode == "python":
                        expected.append(row)
                    elif row != expected[i]:
                        raise AssertionError((i, row, expected[i]))
    if any(stage['errors'] for stage in calls.values()):
        raise AssertionError("Worker errors")
    for key in SYSTEMS:
        stage = calls[key]
        if not stage["batches"] or stage["batches"] != stage["verified"] or stage["fallback"]:
            raise AssertionError(f"Incomplete {key} coverage: {stage}")
        print(key, stage)
    return dict(checkpoints=expected, calls=calls, seconds=times)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--seasons", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".json" or args.output.exists():
        parser.error("choose a new JSON file")
    with TemporaryDirectory(prefix="worldseed-civilization-") as folder:
        base = Path(folder) / "market.db"
        if args.base:
            copyfile(args.base, base)
        else:
            _prepare(base)
        report = check(base, args.seasons)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, allow_nan=False, indent=2)


if __name__ == "__main__":
    main()
