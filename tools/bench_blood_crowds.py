"""Compare Python and Blood at increasing exact outdoor NPC counts on market copies.

The extra residents walk explicit, synthetic trips. They do not add to the
town's aggregate population. A script frame is an input step, not a measured
display refresh. --gpu additionally runs the same trace on a real display.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from hashlib import file_digest
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.bench_market import _copy, _display, _prepare
from tools.blood_terrain.play import live_simulation
from tools.market_trace import FPS, authority, digest, trace
from worldseed.systems import ai
from worldseed.systems.state import NPCState

WARMUP = 10
ARMS = ("python", "blood")
DEFAULT_MARKET = ROOT / ".task-work/paired-market.db"


def _trips(origin):
    """Grow outwards in a fixed order. Leave space between starts for traffic."""
    starts = [(x, y) for y in range(-32, 33) for x in range(-32, 33)
              if not (x + 2*y) % 4 and (abs(x) > 3 or abs(y) > 1)]
    for x, y in sorted(starts, key=lambda xy: xy[0]**2 + xy[1]**2):
        # Prefer moving across the market. The odd offset keeps destinations
        # separate from the starting lattice, even in the largest crowd.
        start = origin.moved(x, y)
        horizontal = (-9 if x > 0 else 9, 0)
        vertical = (0, -9 if y > 0 else 9)
        offsets = (horizontal, vertical) if abs(x) >= abs(y) else (vertical, horizontal)
        yield start, tuple(start.moved(*offset) for offset in offsets)


def _stage(sim, count):
    """Add exact representatives only on the unsaved copy, before any timings."""
    physical = sim.settlement_physicalization
    origin = sim.player_pos
    street = physical.cell_at(origin)
    if not street or not street.road_ids or street.settlement_id not in physical.market_points:
        raise ValueError("expected a staged outdoor market checkpoint")
    if not count:
        return []
    town = sim.state.settlements[street.settlement_id]
    represented = sum(n.alive and n.settlement_id == town.uid for n in sim.state.npcs.values())
    if count > town.population - represented:
        raise ValueError("requested crowd exceeds the town's remaining population")
    added, goals = [], set()

    def available(npc, p):
        if p in goals or (abs(p.x-origin.x) <= 3 and abs(p.y-origin.y) <= 1):
            return False
        cell = physical.cell_at(p)
        if cell and (cell.occupied or cell.structure_id or (cell.parcel_id and not cell.road_ids)):
            return False
        return (physical.passable(p) and sim.world.prepared_tile_at(p) is not None
                and sim.npcs.movement_passable(npc, p, sim.clock.minute))

    for start, destinations in _trips(origin):
        uid = f"benchmark:walker:{len(added):04d}"
        if uid in sim.state.npcs:
            raise ValueError("benchmark NPC already present")
        npc = NPCState(uid, f"Walker {len(added)+1}", 28, "merchant", [],
                       start.x, start.y, start.z, town.uid, town.faction_id, wealth=0,
                       culture_id=town.culture_id, religion_id=town.religion_id)
        if not available(npc, start):
            continue
        goal = next((p for p in destinations if available(npc, p)), None)
        if goal is None:
            continue
        goals.add(goal)
        npc.tasks.append(dict(kind="move", x=goal.x, y=goal.y, z=goal.z, exact=True, physical_path=True))
        sim.state.npcs[uid] = npc
        sim.npcs._index_npc(npc)
        added.append(npc)
        if len(added) == count:
            break
    if len(added) != count:
        raise ValueError(f"only {len(added)} free market trips for {count} requested walkers")
    sim.npcs.settlement_population.bind_settlement(town, reposition_unbound=False)
    managed = {n.uid for n in sim.npcs.tick_managed_npcs(origin)}
    if any(n.uid not in managed or sim.lod.npc_tier(origin, n) != "A" for n in added):
        raise AssertionError("added residents outside the exact tick window")
    return added


def _positions(added):
    return [(n.x, n.y, n.z, n.fx, n.fy) for n in added]


def _capture(scope, sim, added, events):
    """Observe tick results, outdoor motion and live cost queries on untimed runs."""
    tick, plan = sim.npcs.tick_update, ai.local_path
    update = sim.update_free_movement
    added_ids = {n.uid for n in added}
    movers = set()

    def outside():
        return {uid: (n.x, n.y, n.fx, n.fy) for uid, n in sim.state.npcs.items()
                if n.alive and not n.z and uid not in sim.state.interior_actors}

    def motion(*args, **kwargs):
        # Compare each frame's interpolation, excluding changes on fixed ticks
        # such as a resident coming through a door or leaving the street.
        before = outside()
        result = update(*args, **kwargs)
        after = outside()
        moved = {uid for uid in before.keys() & after.keys() if before[uid] != after[uid]}
        movers.update(moved)
        events["frames"].append((len(moved), len(moved & added_ids), digest(after)))
        events["distinct_movers"] = len(movers)
        events["added_movers"] = len(movers & added_ids)
        return result

    def observed(minute, *args, **kwargs):
        result = tick(minute, *args, **kwargs)
        events["ticks"].append((minute, authority(sim), digest(_positions(added))))
        return result

    def search(start, goal, is_passable, *args, **kwargs):
        probes = []

        def cost(p):
            value = is_passable(p)
            probes.append((p.x, p.y, p.z, value))
            return value

        path = plan(start, goal, cost, *args, **kwargs)
        events["paths"].append(digest([(start.x, start.y, start.z), (goal.x, goal.y, goal.z),
                                       probes, [(p.x, p.y, p.z) for p in path]]))
        return path

    scope.enter_context(patch.object(sim.npcs, "tick_update", observed))
    scope.enter_context(patch.object(ai, "local_path", search))
    scope.enter_context(patch.object(sim, "update_free_movement", motion))


def _validate(stats, run, events):
    if not run["movement"]["moving_frames"] or not run["ai_local_path"]["candidate_cost_queries"]:
        raise AssertionError("trace did not move or exercise path searches")
    ticks = run["phases"]["npcs.tick_update"]["count"]
    if not ticks or run["script_backlog_minutes"]:
        raise AssertionError("missing simulation ticks or script backlog")
    if events is not None and (len(events["frames"]) != WARMUP + run["frames"]
                               or len(events["ticks"]) != ticks
                               or len(events["paths"]) != run["ai_local_path"]["requests"]):
        raise AssertionError("incomplete frame, tick or path observation")
    if stats is None:
        return
    if not stats:
        raise AssertionError("missing Blood statistics")
    if any(stage.get("errors") for stage in stats.values()):
        raise AssertionError(f"native worker errors: {stats}")
    outdoor, schedule, activity = stats["outdoor"], stats["schedule"], stats["activity"]
    if (outdoor["batches"] != run["ai_local_path"]["requests"]
            or outdoor["probes"] != run["ai_local_path"]["candidate_cost_queries"]
            or not activity["queries"]
            or schedule["ticks"] != ticks):
        raise AssertionError("incomplete Blood coverage of pathfinding, actors or ticks")
    if events is not None and (any(row["verified"] != row["batches"] for key, row in stats.items()
                                   if key not in ("activity", "schedule"))
                               or activity["verified"] != activity["queries"]
                               or schedule["verified"] != schedule["routines"] + schedule["boundaries"]):
        raise AssertionError("incomplete native comparison")


def _trial(base, count, frames, arm, resolution, distant, *, events=None):
    with _copy(base, distant) as (sim, load_ms), ExitStack() as scope:
        added = _stage(sim, count)
        before = _positions(added)
        worker_ms, stats = 0., {}
        if arm == "blood":
            started = perf_counter()
            stats = scope.enter_context(live_simulation(sim, verify=events is not None))
            worker_ms = (perf_counter() - started) * 1000
        if events is not None:
            _capture(scope, sim, added, events)
        with TemporaryDirectory() as folder, _display(resolution, Path(folder)) as terminal:
            run = trace(sim, WARMUP, frames, terminal)
        _validate(stats if arm == "blood" else None, run, events)
        after = _positions(added)
        moved = sum(a != b for a, b in zip(before, after))
        if count and not moved:
            raise AssertionError("added walkers remained stationary")
        matched = {k: run[k] for k in ("start", "measured_start", "end", "movement",
                                        "initial_sha256", "trajectory_sha256", "final_sha256",
                                        "db_row_changes", "generated_chunks", "ai_local_path")}
        matched.update(moved=moved, changed_tiles=sum(a[:3] != b[:3] for a, b in zip(before, after)),
                       walkers_sha256=digest(after), ticks=run["phases"]["npcs.tick_update"]["count"])
        phases = run["phases"]
        sample = dict(load_ms=load_ms, worker_ms=worker_ms, calls=stats, wall=phases["wall"],
                      simulation=phases["simulation"], ticks=phases["npcs.tick_update"],
                      minute_wall=phases["minute_wall"], slowest=run["slowest"],
                      ordinary=phases["ordinary_wall"], presentation=phases.get("presentation"),
                      over_ms=run["over_ms"], display=run.get("display"),
                      visible=run["visible_counts_sha256"], counters=run["counters"])
        return matched, sample


def _compare(reference, observed):
    if reference != observed:
        changed = [k for k in reference.keys() | observed.keys()
                   if k not in reference or k not in observed or reference[k] != observed[k]]
        raise AssertionError(f"crowd replay differs in {sorted(changed)}")


def benchmark(base, count, frames, rounds, gpu=None, distant=False):
    """Verify each count separately before timing matched, alternating pairs."""
    checks = {}
    for arm in ARMS:
        events = dict(ticks=[], paths=[], frames=[])
        observed, run = _trial(base, count, frames, arm, "simulation", distant, events=events)
        if arm == "python":
            reference, checks = observed, events
        else:
            _compare(reference, observed)
            _compare(checks, events)
    measured = checks["frames"][WARMUP:]
    if count and not checks["added_movers"]:
        raise AssertionError("no added resident walked during the trace")
    motion = dict(distinct=checks["distinct_movers"], added=checks["added_movers"],
                  peak=max(f[0] for f in measured), peak_added=max(f[1] for f in measured),
                  trajectory_sha256=digest(checks["frames"]))
    report = dict(added=count, matched=reference, ticks=checks["ticks"], motion=motion,
                  paths_sha256=digest(checks["paths"]), verified=run["calls"])
    for resolution in (("simulation", gpu) if gpu else ("simulation",)):
        samples, view = [], None
        for i in range(rounds):
            pair = {}
            for arm in (ARMS[::-1] if i % 2 else ARMS):
                observed, sample = _trial(base, count, frames, arm, resolution, distant)
                _compare(reference, observed)
                if resolution != "simulation":
                    current = (sample["display"], sample["visible"])
                    if (not current[1] or current[0]["resolution"] != [1920, 1080]
                            or (view is not None and view != current)):
                        raise AssertionError("display or visible actor counts differ")
                    view = current
                pair[arm] = sample
                print(f"{resolution} +{count} {arm} peak outdoor movers {motion['peak']} "
                      f"mean {sample['wall']['mean_ms']:.3f} ms p95 {sample['wall']['p95_ms']:.3f} ms "
                      f"worst {sample['wall']['worst_ms']:.3f} ms", flush=True)
            samples.append(pair)
        summary = {arm: {key: median(pair[arm]["wall"][key] for pair in samples)
                         for key in ("mean_ms", "p95_ms", "p99_ms", "worst_ms")} for arm in ARMS}
        report[resolution] = dict(samples=samples, median_wall=summary)
    return report


def _fingerprint(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, help="Staged market checkpoint. Defaults to "
                        ".task-work/paired-market.db or a freshly staged temporary market.")
    parser.add_argument("--counts", nargs="+", type=int, default=[0, 32, 64],
                        help="Additional exact outdoor walkers per copy")
    parser.add_argument("--rounds", type=int, choices=range(1, 7), default=1)
    parser.add_argument("--frames", type=int, default=120)
    parser.add_argument("--gpu", choices=("1920x1080",))
    parser.add_argument("--distant", action="store_true", help="Also realize distant aggregate markets")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    base = (args.base or DEFAULT_MARKET).resolve()
    if args.base and not base.is_file():
        parser.error("supply a staged market checkpoint with --base")
    if not 60 <= args.frames <= 600 or not all(0 <= count <= 384 for count in args.counts):
        parser.error("use 60..600 frames and 0..384 additional walkers")
    if args.output and (args.output.resolve().suffix.lower() != ".json"
                        or (args.output.exists() and base.exists() and args.output.samefile(base))):
        parser.error("choose a separate .json output file")
    with TemporaryDirectory() as folder:
        if not base.is_file():
            base = Path(folder) / "market.db"
            _prepare(base)
        report = dict(checkpoint_sha256=_fingerprint(base), frames=args.frames,
                      script_hz=FPS, warmup=WARMUP, rounds=args.rounds, distant=args.distant, runs=[])
        for count in args.counts:
            report["runs"].append(benchmark(base, count, args.frames, args.rounds, args.gpu, args.distant))
        if _fingerprint(base) != report["checkpoint_sha256"]:
            raise AssertionError("source checkpoint changed during the benchmark")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
