"""Experimental single-session adapters for the opt-in GPU launcher and headless replays."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from unittest.mock import patch

from tools.blood_terrain.activity import activity_batches
from tools.blood_terrain.decisions import decision_batches
from tools.blood_terrain.execution import execution_batches
from tools.blood_terrain.extraction import extraction_batches
from tools.blood_terrain.interior_paths import interior_batches, movement_batches
from tools.blood_terrain.markets import markets_batches
from tools.blood_terrain.industry import industry_batches
from tools.blood_terrain.husbandry import husbandry_batches
from tools.blood_terrain.kinship import kinship_batches
from tools.blood_terrain.labor import labor_batches
from tools.blood_terrain.nature import nature_batches
from tools.blood_terrain.outdoor import outdoor_batches
from tools.blood_terrain.poses import pose_batches
from tools.blood_terrain.preparation import prepared_rooms
from tools.blood_terrain.schedule import schedule_batches
from tools.blood_terrain.seaways import seaway_batches
from tools.blood_terrain.society import society_batches
from tools.blood_terrain.spatial import spatial_batches
from tools.blood_terrain.view import view_batches
from tools.blood_terrain.window import ResidentWindow
from tools.blood_terrain.worker import terrain_worker
from worldseed import app


@contextmanager
def live_simulation(sim, *, verify=False, paths_only=False, previous=False, client=None):
    """Own exactly one worker for a running game. Replays fail on any worker error."""
    if (getattr(sim, "mod_hash", None) != "none" or sim.world.generator.version != 9
            or getattr(sim.world, "settlement_plan_version", None) not in (17, 18, 19, 20, 21, 22, 23, 24, 25)):
        raise ValueError("Live Blood requires an unmodded v9 world with v17 through v25 settlements.")
    with ExitStack() as scope:
        if client is None:
            client = scope.enter_context(terrain_worker(require_full=True))
        drafts = {}
        paths = scope.enter_context(interior_batches(sim, client, verify, drafts=drafts))
        stats = {"paths": paths, "activity": {}}
        if not paths_only:
            window = None if previous else ResidentWindow(client, verify)
            stats["activity"] = scope.enter_context(activity_batches(sim, window or client, verify))
            if window is not None:
                stats["window"] = window.stats
                stats["schedule"] = scope.enter_context(schedule_batches(sim, client, verify))
                stats["decisions"] = scope.enter_context(decision_batches(sim, client, verify))
                stats["execution"] = scope.enter_context(execution_batches(sim, client, verify))
                stats["indoor_motion"] = scope.enter_context(movement_batches(sim, client, verify))
                stats["outdoor"] = scope.enter_context(outdoor_batches(sim, client, verify))
                if stats["outdoor"]["errors"]:
                    # This first exchange is before any turn. A failed pipe
                    # cannot serve the remaining adapters or safely be retried.
                    raise RuntimeError("Blood movement table unavailable")
                stats["spatial"] = scope.enter_context(spatial_batches(sim, client, verify))
                if stats["spatial"]["errors"]:
                    raise RuntimeError("Blood live collision table unavailable")
                stats["view"] = scope.enter_context(view_batches(client, verify))
                stats["poses"] = scope.enter_context(pose_batches(client, verify))
                residents = [npc for npc in sim.npcs.nearby_npcs(sim.player_pos, 80)
                             if (not npc.tasks or npc.tasks[0].get("reason") == "settle_in")
                             and npc.uid not in sim.state.interior_actors
                             and sim.lod.npc_tier(sim.player_pos, npc) == "A"]
                stats["spatial"].update(primed_rooms=0, adopted_rooms=0)
                scope.enter_context(prepared_rooms(sim, residents, stats["spatial"], verify, drafts=drafts))
                stats["extraction"] = scope.enter_context(extraction_batches(sim, client, verify, residents=residents))
                stats["labor"] = scope.enter_context(labor_batches(sim, client, verify, residents=residents))
                stats["nature"] = scope.enter_context(nature_batches(sim, client, verify, include_husbandry=False))
                stats["society"] = scope.enter_context(society_batches(sim, client, verify))
                stats["seaways"] = scope.enter_context(seaway_batches(sim, client, verify))
                stats["markets"] = scope.enter_context(markets_batches(sim, client, verify))
                stats["industry"] = scope.enter_context(industry_batches(sim, client, verify))
                from .skydive import town_batches
                stats["town"] = scope.enter_context(town_batches(client,verify))
                stats["husbandry"] = scope.enter_context(husbandry_batches(sim, client, verify))
                stats["kinship"] = scope.enter_context(kinship_batches(sim, client, verify))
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
            announce("Blood gameplay. Schedules, decisions, movement, markets, industry, husbandry and kinship enabled.")
            try:
                return original(ctx, term)
            finally:
                totals = ", ".join(f"{key} {stage['batches']}" for key, stage in stats.items()
                                   if key != "window")
                announce(f"Blood gameplay ended. {totals}. Errors {sum(s['errors'] for s in stats.values())}.")

    with patch.object(app, "run_game", play):
        yield
