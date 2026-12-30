"""Prepared public streets used for first arrivals and guard rotation."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.npc_schedule import schedule_at


def watch_posts(skeleton):
    """Index once on activation, never scan every building piece on a tick."""
    gates = sorted({(p.x,p.y) for p in skeleton.pieces if p.role == "town_gate"})
    services = sorted({tuple(s.entrance) for s in skeleton.structures
                       if not s.destroyed and s.entrance
                       and s.function in {"market", "training_yard", "watchhouse", "barracks"}})
    return tuple(WorldPos(x,y,0) for x,y in gates+services)


def watch_target(physical, npc, town, seed, minute):
    posts = getattr(physical, "watch_posts", {}).get(town.uid)
    if not posts:
        return None
    sector = hash_u64(seed, "ward-patrol", town.uid, npc.uid)
    if sector % 5:
        return posts[(minute // 90 + sector) % len(posts)]


def settle_in(npc, seed, minute, residents):
    """Spread first departures from crowded homes over a few game minutes.

    This is a one-time, saved wait at the first physical home. Actors on
    watch, emergencies and existing work have priority. Never delay a shift
    boundary, reserve a station, move an actor or change the daily timetable.
    """
    if residents < 24 or npc.tasks or npc.outfitted or npc.wounds:
        return
    block = schedule_at(npc, seed, minute)
    if block.activity == "guard":
        return
    waves = min(10, (residents + 7) // 8)
    delay = min(block.end_minute - minute % 1440 - 1,
                hash_u64(seed, "first-home-departure", npc.uid) % waves)
    if delay > 0:
        npc.tasks.append(dict(kind="wait", reason="settle_in", started_minute=minute,
                              complete_minute=minute+delay))


def first_shift(binder, npc, town, occupied):
    """Only unbound recruits with an active shift start on the street."""
    if (not town.founding_population or npc.occupation != "guard"
            or schedule_at(npc,binder.seed,binder.state.clock_minute).activity != "guard"):
        return None
    physical = binder.physicalization
    post = watch_target(physical,npc,town,binder.seed,binder.state.clock_minute)
    if not post:
        return None
    for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
        point = WorldPos(post.x+dx,post.y+dy,0)
        cell = physical.cell_at(point)
        if (cell and cell.road_ids and (point.x,point.y) not in occupied
                and physical.passable(point,True) and not physical.board_at(point)):
            return point.x,point.y
    return None


def landing(sim, fallback):
    """Choose an open road by the final route-bound gate, not a preview anchor."""
    physical = sim.settlement_physicalization
    for uid in physical.active_settlement_ids:
        town = sim.state.settlements[uid]
        if not town.founding_population:
            continue
        market = physical.market_points.get(uid,WorldPos(town.x,town.y,0))
        roads = []
        for p in physical.watch_posts.get(uid, ()):
            cell = physical.cell_at(p)
            if cell and cell.structure_piece_role == "town_gate":
                roads.append(p)
        if not roads:
            roads.append(market)
        def score(point):
            near = sum(n.occupation=="guard" for n in sim.npcs.nearby_npcs(point,5))
            # Prefer a staffed approach seen face-on. A player standing on a
            # side threshold sees the towers end-on, hiding the wall behind.
            span = getattr(physical.cell_at(point), "gate_span", 0)
            return (not near, span == 4, -near, span != 2,
                    abs(point.x-market.x)+abs(point.y-market.y),point.x,point.y)
        for post in sorted(roads,key=score):
            span = getattr(physical.cell_at(post), "gate_span", 0)
            approaches = ((0,1),(0,-1),(1,0),(-1,0),(0,0))
            if span:
                approaches = ((1,0),(-1,0)) if span == 4 else ((0,1),(0,-1))
            for dx,dy in approaches:
                p = WorldPos(post.x+dx,post.y+dy,0)
                cell = physical.cell_at(p)
                if (cell and cell.road_ids and not physical.board_at(p)
                        and not any(sim.npcs.nearby_npcs(p,0)) and sim._prepared_shell_landing(p)):
                    return p
    return fallback


def learn_local_language(sim, point):
    """A new resident speaks the local language of the actual gate or road."""
    from .language import for_town, TRADE
    state, physical = sim.state, sim.settlement_physicalization
    if state.player_origin not in ("village", "capital"):
        return
    cell = physical.cell_at(point)
    town = state.settlements.get(cell.settlement_id) if cell else None
    if town is None:
        # A gateway fallback may be just outside the final road footprint.
        nearby = (state.settlements[uid] for uid in physical.active_settlement_ids)
        town = min(nearby, key=lambda t: (abs(t.x-point.x)+abs(t.y-point.y), t.uid), default=None)
    if town and (code := for_town(state, town)) != TRADE:
        state.player_languages[code] = 100
