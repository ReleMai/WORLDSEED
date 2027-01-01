"""Local water trips use real well fixtures, activity leases and carried flasks."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.systems.activities import ActivityAffordance
from worldseed.systems import npc_metabolism, yard_work
from worldseed.systems.water_access import natural_source


WATER = "core:clean_water"
DRAW = "core:draw_settlement_water"


def _live_well(system, piece, *, barrels=False):
    definition = system.registry.settlement_pieces.get(piece.piece_id)
    if definition is None or not ("well" in definition.tags or barrels and piece.piece_id == yard_work.BARREL):
        return False
    lookup = getattr(system.physicalization, "structure_by_id", None)
    owner = lookup(piece.structure_plan_id) if lookup else None
    return not getattr(owner, "destroyed", False)


def well_stations(system, npc, town, *, barrels=False):
    """Allow only actual cardinal approaches. A building's front door is not a well."""
    plan = system.physicalization.skeleton_for(town.uid)
    if not plan or npc.z != 0:
        return []
    sites = []
    for piece in plan.pieces:
        if not _live_well(system, piece, barrels=barrels):
            continue
        use = system.activities._use_position(piece)
        if not use or use[2] or abs(use[0]-piece.x) + abs(use[1]-piece.y) != 1:
            continue
        sites.append(ActivityAffordance(
            uid=f"affordance:water:{piece.uid}", activity="draw_water",
            settlement_id=town.uid, target_uid=piece.uid, target_kind="fixture",
            workplace_role="farmer", x=piece.x, y=piece.y, z=0,
            use_x=use[0], use_y=use[1], use_z=0,
            tags=("barrel" if piece.piece_id == yard_work.BARREL else "well","water")))
    return sorted(sites, key=lambda s:(abs(npc.x-s.use_x)+abs(npc.y-s.use_y), s.target_uid))


def redirect_occupied_source(ai, npc, row, task, minute):
    """Keep the water source and exclusive lease, moving only the standing spot."""
    bank = row.target_kind == "bank" and row.activity == "drink_freshwater"
    well = row.target_kind == "fixture" and row.activity == "draw_water"
    if (row.actor_uid != npc.uid or row.status != "reserved" or not (well or bank)
            or row.metadata.get("space_id") or npc.z != 0):
        return
    current = WorldPos(row.use_x, row.use_y, row.use_z)
    if ai.movement_passable(npc, current, minute):
        return
    def legal_step(actor, p):
        if bank:
            # Some water terrain permits wading. An alternate bank or a
            # courtesy step must still be on already-prepared dry ground.
            tile = ai.world.prepared_tile_at(p)
            if not tile or natural_source(tile) or not tile.terrain.passable:
                return False
        return ai.movement_passable(actor, p, minute)
    stand = []
    for dx, dy in ((0,-1),(-1,0),(1,0),(0,1)):
        p = WorldPos(row.x+dx, row.y+dy)
        if p == current or not legal_step(npc, p):
            continue
        lookup = getattr(ai.settlement_physicalization, "cell_at", None)
        cell = lookup(p) if lookup else None
        if getattr(cell, "structure_id", ""):
            continue
        stand.append(p)
    if stand:
        p = min(stand, key=lambda p: abs(p.x-npc.x)+abs(p.y-npc.y))
        row.use_x, row.use_y = p.x, p.y
        task.update(x=p.x, y=p.y)
        for key in ("_local_path", "_local_path_goal", "_route_failures", "_yield_until"):
            task.pop(key, None)
        return
    # A hungry resident may repeatedly wait for food on the only usable
    # side of the source. Ask them to take a normal step off the approach.
    # Never displace an active worker or transfer their goods.
    for other in ai.nearby_npcs(current, 0):
        if (other.uid == npc.uid or other.uid in ai.state.interior_actors or not other.tasks
                or other.tasks[0].get("kind") != "wait"):
            continue
        for dx, dy in ((0,-1),(-1,0),(1,0),(0,1)):
            p = current.moved(dx, dy)
            if legal_step(other, p):
                other.tasks.insert(0, dict(kind="move", physical_path=True, exact=True,
                                           x=p.x, y=p.y, z=p.z, clear_frontage=True))
                return


def _banks(system, npc, town):
    """Check prepared shoreline near the actor and on bounded village spokes."""
    read = getattr(system.world, "prepared_tile_at", None)
    if not read or npc.z != 0:
        return
    def candidates():
        for r in range(1, 9):
            for dx in range(-r,r+1):
                yield WorldPos(npc.x+dx,npc.y+r-abs(dx))
                if abs(dx) != r:
                    yield WorldPos(npc.x+dx,npc.y-r+abs(dx))
        for r in range(1, 49):
            for side in (0,1,-1,r//2,r):
                for dx,dy in ((r,side),(-side,r),(-r,-side),(side,-r)):
                    yield WorldPos(town.x+dx,town.y+dy)
    blocked = getattr(system.resources, 'blocks_movement', None)
    for pos in candidates():
        tile = read(pos)
        if tile is None or natural_source(tile) != "fresh":
            continue
        edges = (pos.moved(dx,dy) for dx,dy in ((0,-1),(-1,0),(1,0),(0,1)))
        for edge in sorted(edges,key=lambda p:abs(p.x-town.x)+abs(p.y-town.y)):
            land = read(edge)
            if not land or natural_source(land) or not system.activities._position_available(edge.x,edge.y,0):
                continue
            # Terrain alone can look passable underneath a solid tree.
            # A reservation there would strand a thirsty walker every shift.
            if blocked and blocked(edge):
                continue
            uid = f"bank:{pos.x}:{pos.y}:0"
            yield ActivityAffordance(
                uid=f"affordance:{uid}", activity="drink_freshwater", settlement_id=town.uid,
                target_uid=uid, target_kind="bank", workplace_role="", x=pos.x, y=pos.y, z=0,
                use_x=edge.x, use_y=edge.y, use_z=0, tags=("freshwater",))
            break


def draw_tasks(system, npc, town, minute, phase, *, demand=0, process_id=""):
    """Reserve one source. No inventory changes until the timed activity finishes.

    For a drink, distinguish no source (None) from a busy source (empty list).
    """
    drinking = phase == "drink"
    proc = system.registry.settlement_processes[DRAW]
    volume = int(proc.outputs[WATER])
    fit = system.goods.carry_fit(npc, WATER)
    if not drinking:
        if phase == "irrigation":
            # One well bucket per trip. A reusable waterskin frees capacity
            # for an extra plot, bounded by the settlement draw recipe.
            volume = min(volume, demand, fit, 3 + int(npc.inventory.get("core:waterskin", 0) > 0))
        if volume <= 0 or fit < volume:
            return []
    sites = well_stations(system, npc, town, barrels=drinking and town.stocks.get(WATER,0)>0)
    if drinking and not sites:
        sites = _banks(system, npc, town)
    found = False
    for station in sites:
        found = True
        duration = 5 if drinking else max(8, int(proc.minutes or 12))
        row = system.activities.reserve(npc, station, minute, duration_minutes=duration,
                                        lease_minutes=240, phase=phase)
        if row is None:
            continue
        row.metadata["water_quantity"] = 0 if drinking else volume
        action = "draw_well_water"
        if drinking:
            action = "drink_freshwater" if station.target_kind == "bank" else "drink_well"
        tasks = system.activities._tasks_for(row, action, on_complete="profession_water")
        for step in tasks:
            step.update(profession_task=True, water_use=phase, process_id=process_id,
                        assigned_day=npc.work_assignment_day)
            if step["kind"] == "move":
                step.update(physical_path=True, exact=True)
        return tasks
    return [] if found or not drinking else None


def plan_drink(system, npc, town, minute):
    """Only non-materialized towns may fold domestic drinking into a coarse visit."""
    if not materialized(system, town):
        return None
    sip = {"kind":"perform", "action":"drink", "water_use":"carried"}
    if npc.inventory.get(WATER, 0) > 0:
        return [sip]
    trip = draw_tasks(system, npc, town, minute, "drink")
    if trip:
        return trip
    if system.goods.carry_fit(npc, WATER):
        # A paid market purchase or withdrawal still needs the original walk.
        supply = system._withdraw_tasks(npc, town, None, {WATER:1}, minute, DRAW)
        if supply:
            return supply + [sip]
    # A busy well can be booked for hours. Repeating a failed 15-minute
    # wait indefinitely starves the next meal, sleep and shift. Keep one
    # failed search and retry sooner for congestion than for a dry town.
    npc.memories = [m for m in npc.memories if m.get("type") != "water_shortage"][-39:]
    npc.memories.append(dict(minute=minute, type="water_shortage", subject=town.uid,
                             busy=trip is not None, salience=3, valence=-2))
    return [{"kind":"wait", "reason":"water", "duration_minutes":15}]


def retry_later(npc, town, minute):
    if npc.inventory.get(WATER, 0):
        return False
    return any(m.get("type") == "water_shortage" and m.get("subject") == town.uid
               and 0 <= minute - m["minute"] < (60 if m.get("busy") else 90)
               for m in reversed(npc.memories))


def materialized(system, town):
    projection = getattr(system, "physicalization", None)
    return bool(projection and projection.skeleton_for(town.uid))


def drink(system, npc, town, task):
    if npc.inventory.get(WATER, 0):
        item = system.registry.items.get(WATER) if system else None
        if item and use_flask(npc):
            npc_metabolism.drink(npc, int(item.hydration))
    elif not task.get("water_use") and not materialized(system, town):
        npc.thirst = max(0, npc.thirst - 55)


def use_flask(npc):
    amount = npc.inventory.get(WATER, 0)
    if amount <= 0:
        return False
    if amount == 1:
        del npc.inventory[WATER]
    else:
        npc.inventory[WATER] = amount - 1
    return True


def complete_water(system, npc, town, task, minute):
    row = system.state.activity_reservations.get(str(task.get("reservation_uid", "")))
    if (row is None or row.actor_uid != npc.uid or row.settlement_id != town.uid
            or row.status != "completed" or system._production_completed(task)
            or (npc.x, npc.y, npc.z) != (row.use_x, row.use_y, 0)
            or npc.uid in system.state.interior_actors
            or abs(row.x-npc.x) + abs(row.y-npc.y) != 1):
        return False
    if row.target_kind == "bank" and row.phase == "drink":
        tile = system.world.prepared_tile_at(WorldPos(row.x, row.y, 0))
        if tile is None or natural_source(tile) != "fresh":
            return False
    else:
        plan = system.physicalization.skeleton_for(town.uid)
        if not plan or row.activity != "draw_water":
            return False
        piece = next((p for p in plan.pieces if p.uid == row.target_uid and (p.x,p.y) == (row.x,row.y)), None)
        if not piece or not _live_well(system,piece,barrels=row.phase=="drink"):
            return False
        # Never draw an irrigation batch or refill a flask from a town barrel.
        if piece.piece_id == yard_work.BARREL and not yard_work.drink(town):
            return False
    if row.phase == "drink":
        npc_metabolism.drink(npc, 45 if row.target_kind == "bank" else 55)
    else:
        proc = system.registry.settlement_processes[DRAW]
        # Older in-progress water jobs had no explicit quantity.
        limit = proc.outputs[WATER]
        qty = row.metadata.get("water_quantity", limit)
        if (row.phase not in {"irrigation","draw_water"} or npc.occupation != "farmer"
                or not 0 < qty <= limit or system.goods.carry_fit(npc,WATER) < qty):
            return False
        system.goods.add_to_actor(npc, WATER, qty)
        system._gain_xp(npc, "hauling", 6)
        if row.phase == "draw_water" and task.get("assigned_day") == npc.work_assignment_day:
            npc.work_hours_today = min(24, npc.work_hours_today + 1)
    system._mark_production_completed(task)
    return True
