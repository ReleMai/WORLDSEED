"""Experimental single-session adapters for the opt-in GPU launcher and headless replays."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from unittest.mock import patch

from tools.blood_terrain.activity import activity_batches
from tools.blood_terrain.interior_paths import interior_batches
from tools.blood_terrain.worker import terrain_worker
from worldseed import app


@contextmanager
def live_simulation(sim, *, verify=False, paths_only=False):
    """Own exactly one worker for a running game. Replays fail on any worker error."""
    if (getattr(sim, "mod_hash", None) != "none" or sim.world.generator.version != 9
            or getattr(sim.world, "settlement_plan_version", None) != 17):
        raise ValueError("Live Blood requires an unmodded v9 world with v17 settlements.")
    with ExitStack() as scope:
        client = scope.enter_context(terrain_worker(require_full=True))
        paths = scope.enter_context(interior_batches(sim, client, verify))
        actors = {} if paths_only else scope.enter_context(activity_batches(sim, client, verify))
        yield {"paths": paths, "activity": actors}


@contextmanager
def preview_gameplay(report=None):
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
            try:
                stats = scope.enter_context(live_simulation(ctx.sim))
            except (OSError, ValueError, RuntimeError, EOFError) as exc:
                announce(f"Python gameplay. {exc}")
                return original(ctx, term)
            announce("Blood gameplay. NPC selection and indoor paths enabled.")
            try:
                return original(ctx, term)
            finally:
                actors, paths = stats["activity"], stats["paths"]
                announce(f"Blood gameplay ended. {actors['batches']} actor batches, "
                         f"{paths['batches']} indoor searches, {actors['errors'] + paths['errors']} errors.")

    with patch.object(app, "run_game", play):
        yield
