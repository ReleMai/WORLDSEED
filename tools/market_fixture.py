"""Disposable, seeded market street for the opt-in gameplay benchmark."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Position
from worldseed.systems.foot_collision import resident_at, sweep
from worldseed.systems.lod import LODSystem

SEED = "worldseed-market-0"


def _street_start(sim):
    """Find an eastbound pair on a public road by a real, intact marketplace."""
    physical = sim.settlement_physicalization
    for uid, market in sorted(physical.market_points.items()):
        if not physical.destination_for_function(uid, ("market",)):
            continue

        def clear(point):
            cell = physical.cell_at(point)
            return (cell and cell.road_ids and not physical.board_at(point)
                    and not resident_at(sim, point) and sim._prepared_shell_landing(point))

        # Use the actual radius and occlusion rules without revealing candidates.
        # Score both ends so a single busy tile does not dominate the walk.
        opaque = {}

        def people(point):
            r = sim.visibility_radius(point)
            return sum(n.uid not in sim.state.interior_actors
                       and (n.x-point.x)**2 + (n.y-point.y)**2 <= r*r
                       and sim._visible_from(point, WorldPos(n.x, n.y, n.z), opaque)
                       for n in sim.npcs.nearby_npcs(point, r))

        choices = []
        for dy in range(-8, 9):
            for dx in range(-8, 8):
                distance = abs(dx) + abs(dy)
                if max(distance, abs(dx + 1) + abs(dy)) > 8:
                    continue
                point = market.moved(dx, dy)
                east = point.moved(1, 0)
                if (clear(point) and clear(east)
                        and sweep(sim, point.x + .5, point.y + .5, 1, 0, point.z) == 1.):
                    choices.append((-min(people(point), people(east)), distance, dy, dx, point))
        if choices:
            return min(choices)[-1]
    raise ValueError("No clear public road beside an active market for this seed")


def _stage_street(sim):
    start = _street_start(sim)
    sim.entities.get(sim.player_id, Position).value = start
    sim._ensure_nearby_world(start)
    sim._refresh_combat_candidates()
    sim._discover(start)


def _add_distant_markets(sim):
    """Prepare bounded, non-local 2x2 faction blocks without promoting people."""
    town = sim.state.settlements[sim.settlement_physicalization.active_settlement_ids[0]]
    gx, gy = town.region_x // 2 * 2, town.region_y // 2 * 2
    original = set(sim.state.settlements)
    # A two-block ring leaves at least two whole regions before any new town.
    for dy in range(-4, 5, 2):
        for dx in range(-4, 5, 2):
            if max(abs(dx), abs(dy)) != 4:
                continue
            for x, y in ((gx + dx + i, gy + dy + j) for j in (0, 1) for i in (0, 1)):
                row = sim.society_gen.settlement_for_cell(x, y)
                if row:
                    # The seed town isn't inserted independently. The existing
                    # hinterland factory owns all four aggregate ledgers.
                    sim.society_gen.prepare_hinterland(sim.state, row[0])
                    break
    new = set(sim.state.settlements) - original
    if not new:
        raise ValueError("No additional markets available for this seed")
    regions = set(sim.state.realized_regions)
    for uid in new:
        peer = sim.state.settlements[uid]
        regions.add(f"{peer.region_x},{peer.region_y}")
    sim.state.realized_regions = sorted(regions)


def make_market(path: Path, seed: str = SEED) -> app.GameContext:
    """Reserve a fresh path exclusively. Caller owns the returned database."""
    path.touch(exist_ok=False)
    selection = app.StartSelection(path, True, "Market benchmark", seed.encode().hex(),
                                   "Benchmark", "capital")
    ctx = app._load_context(selection)
    try:
        _stage_street(ctx.sim)
        return ctx
    except BaseException:
        ctx.db.close()
        raise


def load_market(path: Path, distant: bool = False) -> app.GameContext:
    """Open a disposable copy of the staged checkpoint with no offline advance."""
    with patch.object(LODSystem, "offline_minutes", return_value=0):
        ctx = app._load_context(app.StartSelection(path, False))
    try:
        if distant:
            _add_distant_markets(ctx.sim)
        return ctx
    except BaseException:
        ctx.db.close()
        raise
