"""Opt-in live simulation spikes on an already disposable market world.

The lead-in uses normal wait commands. Only the final live minute and (when
due) routine checkpoint are timed. Never call this on a player's context.
"""
from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import patch

from tools.market_trace import timed_method
from worldseed import app
from worldseed.config import AUTOSAVE_TURNS, MINUTES_PER_ACTION
from worldseed.profiling import RuntimeProfiler
from worldseed.sim.commands import WaitCommand


def _travelers(sim):
    for records in (sim.state.caravans, sim.state.migration_cohorts):
        for trip in records.values():
            if trip.status == "traveling":
                yield trip


def _cross(sim, *, save=False, advance=None):
    minute = sim.clock.minute + 1
    due = [(trip, trip.arrive_minute) for trip in _travelers(sim)
           if minute % 60 == 0 and trip.arrive_minute <= minute]
    profiler = RuntimeProfiler(enabled=True, max_samples=128)
    with ExitStack() as stack:
        stack.enter_context(patch.object(sim, "profiler", profiler))
        for name in ("npcs.decision_update", "npcs.tick_update", "economy.process_caravans",
                     "migration.process", "households.hourly_update", "workplace_logistics.hourly_update",
                     "households.daily_update", "economy.daily_update", "territory.daily_update",
                     "economy._ensure_routes", "route_planner.sync_network", "economy._create_caravans",
                     "professions._logging_plan", "professions._tree_target", "territory.prepare_sites",
                     "territory.materialize_region", "world.generator.generate_chunk"):
            stack.enter_context(timed_method(sim, profiler, name))
        if advance is not None:
            with profiler.measure("simulation.wait_minute"):
                advance(1)
        elif sim.advance_realtime(1) != 1:
            return None
        if save:
            db = sim.world.delta_source
            ctx = app.GameContext(db, sim.registry, sim.world, sim.entities, sim, sim.player_id)
            app._save(ctx, backup=False)
    stages = profiler.snapshot()["stages"]
    # Timings are inclusive. A midnight sample also includes the hourly tick.
    sample = {
        "minute": minute, "hour": minute % 60 == 0, "day": minute % 1440 == 0,
        "due": len(due), "arrived": sum(t.status == "arrived" for t, _ in due),
        "earliest_due_minute": min((deadline for _, deadline in due), default=None),
        "generated_chunks": stages.get("world.generator.generate_chunk", {}).get("count", 0),
        "phase_ms": {k: round(v["count"] * v["mean_ms"], 4)
                     if v["window_count"] == v["count"] else None for k, v in stages.items()},
    }
    if save:
        sample["autosave_turn"] = sim.turn
        sample["state_bytes"] = db.connection.execute(
            "SELECT length(CAST(payload_json AS BLOB)) FROM sim_state WHERE slot=1"
        ).fetchone()[0]
    return sample


def measure_boundaries(sim):
    """Mutate the supplied scratch world only, over at most two game days."""
    start = sim.clock.minute
    samples = []
    missing = {"hour", "day", "autosave", "arrival"}

    def record(sample):
        samples.append(sample)
        if sample["hour"]:
            missing.discard("day" if sample["day"] else "hour")
        if sample["arrived"]:
            missing.discard("arrival")
        if "autosave_turn" in sample:
            missing.discard("autosave")

    # Measure a fresh session's first routine save and first real-time hour.
    reason = "No matching crossing in the bounded sample"
    for turn in range(1, max(60, AUTOSAVE_TURNS) + 1):
        if turn == AUTOSAVE_TURNS or (sim.clock.minute + 1) % 60 == 0:
            sample = _cross(sim, save=turn == AUTOSAVE_TURNS)
            if not sample:
                break
            record(sample)
        elif sim.advance_realtime(1) != 1:
            break

    # Use the live timed-action hook within one committed wait. Ending a
    # separate command just before midnight can put the player into combat
    # at sunset. Never clear hostile intent or advance a paused player.
    now = sim.clock.minute
    hour = (now // 60 + 1) * 60
    targets = set()
    if "hour" in missing:
        targets.add(hour)
    if "day" in missing:
        targets.add((now // 1440 + 1) * 1440)
    if "arrival" in missing:
        due = min((trip.arrive_minute for trip in _travelers(sim)), default=None)
        if due is not None:
            # Logistics runs at the first hour at or after the deadline.
            arrival = max(hour, (due + 59) // 60 * 60)
            if arrival <= start + 2 * 1440:
                targets.add(arrival)

    def progress(command, minutes, advance):
        end = sim.clock.minute + minutes
        for target in sorted(targets):
            if target > end:
                break
            lead = target - sim.clock.minute - 1
            if lead:
                advance(lead)
            record(_cross(sim, advance=advance))
        if sim.clock.minute < end:
            advance(end - sim.clock.minute)

    if sim.combat_active():
        reason = "Combat paused real-time advancement"
    elif targets:
        duration = max(MINUTES_PER_ACTION, max(targets) - now)
        with patch.object(sim, "_action_progress_callback", progress, create=True):
            sim.execute(WaitCommand(sim.player_id, duration))
    return {"start_minute": start, "autosave_interval": AUTOSAVE_TURNS, "samples": samples,
            "skipped": {name: reason for name in sorted(missing)}}
