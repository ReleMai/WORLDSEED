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


def drill_posts(skeleton):
    yards = {s.uid for s in skeleton.structures if s.function == "training_yard" and not s.destroyed}
    return tuple(WorldPos(x,y,0) for x,y in sorted(
        (p.x,p.y) for p in skeleton.pieces if p.role == "training_fixture" and p.structure_plan_id in yards))


def finish_drill(ai, npc, minute):
    if ai.professions is None or not 420 <= minute%1440 < 1080:
        return
    from .yard_work import DRILLS
    physical = ai.settlement_physicalization
    for post in getattr(physical,"drill_posts",{}).get(npc.settlement_id,()):
        if npc.z != post.z or abs(npc.x-post.x)+abs(npc.y-post.y) != 1:
            continue
        piece = physical.piece_def_at(post)
        if piece and piece.id in DRILLS:
            npc.facing_dx, npc.facing_dy = post.x-npc.x, post.y-npc.y
            ai.professions._gain_xp(npc,DRILLS[piece.id],3)
            break


def watch_target(physical, npc, town, seed, minute):
    posts = getattr(physical, "watch_posts", {}).get(town.uid)
    if not posts:
        return None
    sector = hash_u64(seed, "ward-patrol", town.uid, npc.uid)
    if minute%1440 >= 1140 or minute%1440 < 360:
        # Short beats keep the watch circulating through prepared entrances.
        from . import watch_duty
        return posts[(sector + watch_duty.phase(minute,3,0)) % len(posts)]
    drills = getattr(physical,"drill_posts",{}).get(town.uid,())
    if drills and 420 <= minute%1440 < 1020:
        from . import watch_duty
        if watch_duty.phase(minute,3,sector%4) == 0:
            return drills[(sector//4 + minute//120) % len(drills)]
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
    """Only unbound recruits with an active shift start at their worksite."""
    if (npc.occupation == "farmer" and not npc.outfitted
            and schedule_at(npc, binder.seed, binder.state.clock_minute).is_work):
        physical = binder.physicalization
        skeleton = physical.skeleton_for(town.uid)
        if skeleton and getattr(skeleton.plan, "version", 0) >= 19:
            from .land_titles import _fields, _owner
            fields = [p for p in _fields(skeleton) if _owner(town, p) != "player"]
            # Prefer an unstaffed parcel, with a deterministic place along a row.
            fields.sort(key=lambda f: (sum(tuple(cell) in occupied for cell in f.cells), f.uid))
            for field in fields:
                start = hash_u64(binder.seed, "first-field-row", field.uid, npc.uid) % len(field.cells)
                for i in range(len(field.cells)):
                    x,y = field.cells[(start+i) % len(field.cells)]
                    p = WorldPos(x,y,0)
                    if ((x,y) not in occupied and physical.field_at(p) is field
                            and physical.passable(p, True) and not physical.board_at(p)):
                        return x,y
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


def _warm_street(sim, center):
    """Only used during initial generation or explicit save recovery."""
    from worldseed.config import LOAD_WARM_CHUNK_RADIUS
    from worldseed.core.coords import pregen_bounds, split_world
    world = sim.world
    if all(world.cache.peek(split_world(center.moved(dx,dy))[0]) is not None
           for dx in (-12,0,12) for dy in (-12,0,12)):
        return
    radius = LOAD_WARM_CHUNK_RADIUS
    hydro = world.generator.hydrology
    if hydro is not None:
        bounds = pregen_bounds(center, radius)
        hydro.prepare_world_bounds(*bounds, persist=True)
        world.prepare_coastal_mouths(bounds)
    world.warm_region(center, radius)
    sim.resources.pre_generate(center, radius, persist=True)


def gate_approach(sim, uid):
    """Arrive looking down a continuous stretch of street toward a real gate."""
    from .foot_collision import resident_at, sweep
    physical = sim.settlement_physicalization
    plan = physical.skeleton_for(uid).plan
    posts = []
    for point in physical.watch_posts.get(uid, ()):
        cell = physical.cell_at(point)
        if cell and cell.structure_piece_role == "town_gate":
            # Span 4 is a vertical wall. The other spans face north/south.
            horizontal = cell.gate_span == 4
            delta = point.x-plan.anchor_x if horizontal else point.y-plan.anchor_y
            sign = 1 if delta >= 0 else -1
            step = (sign,0) if horizontal else (0,sign)
            posts.append((cell.gate_span != 2, -abs(delta), point.y, point.x, step))
    best = None
    for _, _, y, x, (dx,dy) in sorted(posts)[:8]:
        p = WorldPos(x,y)
        _warm_street(sim, p)
        for distance in range(1,4):
            q = p.moved(dx,dy)
            cell = physical.cell_at(q)
            if (not cell or not cell.road_ids or cell.settlement_id != uid
                    or not physical.passable(q) or not sim._prepared_shell_landing(q)
                    or physical.board_at(q) or resident_at(sim,q)
                    or sweep(sim,p.x+.5,p.y+.5,dx,dy,0) < 1.):
                break
            p = q
            if distance == 3:
                return p
            if not best or distance > best[0]:
                best = distance, p
    if best:
        return best[1]
    # Unfortified settlements still have a surveyed edge of the public
    # street network. Do not drop a new arrival in the market by default.
    for x,y in sorted(getattr(plan,"gateway_cells",()))[:8]:
        point = WorldPos(x,y)
        cell = physical.cell_at(point)
        if not cell or not cell.road_ids or cell.settlement_id != uid:
            continue
        _warm_street(sim,point)
        if (physical.passable(point) and sim._prepared_shell_landing(point)
                and not physical.board_at(point) and not resident_at(sim,point)):
            for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                other = physical.cell_at(point.moved(dx,dy))
                if (other and other.road_ids and other.settlement_id == uid
                        and sweep(sim,x+.5,y+.5,dx,dy,0) == 1.):
                    return point
    return None


def public_street(sim, uid):
    """Find a street on the final plan, with space to walk off in at least two directions."""
    from .foot_collision import resident_at, sweep
    from .inn_staff import sites_for
    physical = sim.settlement_physicalization
    town = sim.state.settlements[uid]
    market = physical.market_points.get(uid, WorldPos(town.x, town.y))
    inns = sites_for(physical.skeleton_for(uid))
    inns.sort(key=lambda s: (abs(s.entrance[0]-market.x)+abs(s.entrance[1]-market.y), s.uid))
    if not inns:
        return None

    def clear(p):
        return (physical.passable(p) and sim._prepared_shell_landing(p)
                and not resident_at(sim,p))

    centers = [physical.frontage_for(s.uid) or WorldPos(*s.entrance) for s in inns[:2]]
    for center in dict.fromkeys([*centers, market]):
        _warm_street(sim, center)
        best = None
        for radius in range(1, 10):
            for dy in range(-radius,radius+1):
                for dx in sorted({radius-abs(dy), abs(dy)-radius}):
                    p = center.moved(dx,dy)
                    cell = physical.cell_at(p)
                    if not cell or cell.settlement_id != uid or not cell.road_ids or not clear(p):
                        continue
                    exits = sum(clear(p.moved(a,b)) and
                                sweep(sim,p.x+.5,p.y+.5,a,b,0) == 1.
                                for a,b in ((1,0),(-1,0),(0,1),(0,-1)))
                    if exits == 4:
                        return p
                    if exits >= 2 and (best is None or exits > best[0]):
                        best = exits,p
            if best and radius >= 4:
                return best[1]
    return None


def landing(sim, fallback):
    """Choose an open road by the final route-bound gate, not a preview anchor."""
    physical = sim.settlement_physicalization
    if getattr(sim.world, "settlement_plan_version", 1) >= 22:
        from .workshop_start import NoFrontage
        from worldseed.core.coords import region_for_chunk, split_world
        region = region_for_chunk(split_world(fallback)[0])
        for uid in sorted(physical.active_settlement_ids):
            town = sim.state.settlements[uid]
            if ((town.region_x,town.region_y) == (region.x,region.y)
                    and town.is_capital == (sim.state.player_origin == "capital")):
                if sim.world.settlement_plan_version >= 26 and sim.state.player_origin == "village":
                    if point := gate_approach(sim,uid):
                        return point
                if point := public_street(sim,uid):
                    return point
        raise NoFrontage("No clear street by a tavern in this settlement.")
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
