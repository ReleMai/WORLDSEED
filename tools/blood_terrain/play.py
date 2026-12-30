"""Experimental single-session adapters for the opt-in GPU launcher and headless replays."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from unittest.mock import patch

from tools.blood_terrain.activity import activity_batches
from tools.blood_terrain.decisions import decision_batches
from tools.blood_terrain.extraction import extraction_batches
from tools.blood_terrain.interior_paths import interior_batches, movement_batches
from tools.blood_terrain.outdoor import outdoor_batches
from tools.blood_terrain.schedule import schedule_batches
from tools.blood_terrain.window import ResidentWindow
from tools.blood_terrain.worker import terrain_worker
from worldseed import app


@contextmanager
def live_simulation(sim, *, verify=False, paths_only=False, previous=False, client=None):
    """Own exactly one worker for a running game. Replays fail on any worker error."""
    if (getattr(sim, "mod_hash", None) != "none" or sim.world.generator.version != 9
            or getattr(sim.world, "settlement_plan_version", None) != 17):
        raise ValueError("Live Blood requires an unmodded v9 world with v17 settlements.")
    with ExitStack() as scope:
        if client is None:
            client = scope.enter_context(terrain_worker(require_full=True))
        paths = scope.enter_context(interior_batches(sim, client, verify))
        stats = {"paths": paths, "activity": {}}
        if not paths_only:
            window = None if previous else ResidentWindow(client, verify)
            stats["activity"] = scope.enter_context(activity_batches(sim, window or client, verify))
            if window is not None:
                stats["window"] = window.stats
                stats["schedule"] = scope.enter_context(schedule_batches(sim, client, verify))
                stats["decisions"] = scope.enter_context(decision_batches(sim, client, verify))
                stats["indoor_motion"] = scope.enter_context(movement_batches(sim, client, verify))
                stats["outdoor"] = scope.enter_context(outdoor_batches(sim, client, verify))
                stats["extraction"] = scope.enter_context(extraction_batches(sim, client, verify))
        yield stats


@contextmanager
def preview_gameplay(report=None, *, startup=None):
    """Fallback is possible on entry. Never restart or replay a partially executed turn."""
    original = app.run_game

    def announce(message):
        if report:
            try:
                report(message)
            except (OSError, UnicodeError):
                pass

    def play(ctx, term):
        with ExitStack() as scope:
            client = startup.take(ctx.sim, scope) if startup is not None else None
            try:
                stats = scope.enter_context(live_simulation(ctx.sim, client=client))
            except (OSError, ValueError, RuntimeError, EOFError) as exc:
                announce(f"Python gameplay. {exc}")
                return original(ctx, term)
            announce("Blood gameplay. Schedules, decisions, work planning and movement enabled.")
            try:
                return original(ctx, term)
            finally:
                totals = ", ".join(f"{key} {stage['batches']}" for key, stage in stats.items()
                                   if key != "window")
                announce(f"Blood gameplay ended. {totals}. Errors {sum(s['errors'] for s in stats.values())}.")

    with patch.object(app, "run_game", play):
        yield
