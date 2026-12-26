"""Local water trips use real well fixtures, activity leases and carried flasks."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.systems.activities import ActivityAffordance
from worldseed.systems.water_access import natural_source


WATER = "core:clean_water"
DRAW = "core:draw_settlement_water"


def _live_well(system, piece):
    definition = system.registry.settlement_pieces.get(piece.piece_id)
    if definition is None or "well" not in definition.tags:
        return False
    lookup = getattr(system.physicalization, "structure_by_id", None)
    owner = lookup(piece.structure_plan_id) if lookup else None
    return not getattr(owner, "destroyed", False)


def well_stations(system, npc, town):
    """Allow only actual cardinal approaches. A building's front door is not a well."""
    plan = system.physicalization.skeleton_for(town.uid)
    if not plan or npc.z != 0:
        return []
    sites = []
    for piece in plan.pieces:
        if not _live_well(system, piece):
            continue
        use = system.activities._use_position(piece)
        if not use or use[2] or abs(use[0]-piece.x) + abs(use[1]-piece.y) != 1:
            continue
        sites.append(ActivityAffordance(
            uid=f"affordance:water:{piece.uid}", activity="draw_water",
            settlement_id=town.uid, target_uid=piece.uid, target_kind="fixture",
            workplace_role="farmer", x=piece.x, y=piece.y, z=0,
            use_x=use[0], use_y=use[1], use_z=0, tags=("well","water")))
    return sorted(sites, key=lambda s:(abs(npc.x-s.use_x)+abs(npc.y-s.use_y), s.target_uid))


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
    sites = well_stations(system, npc, town)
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
    if trip is None:
        # Do not let a completely dry site lock out meals and sleep forever.
        # Preserve one failed search in the same bounded memory as social visits.
        npc.memories = [m for m in npc.memories if m.get("type") != "water_shortage"][-39:]
        npc.memories.append(dict(minute=minute, type="water_shortage", subject=town.uid,
                                 salience=3, valence=-2))
    return [{"kind":"wait", "reason":"water", "duration_minutes":15}]


def retry_later(npc, town, minute):
    if npc.inventory.get(WATER, 0):
        return False
    return any(m.get("type") == "water_shortage" and m.get("subject") == town.uid
               and 0 <= minute - m["minute"] < 90 for m in reversed(npc.memories))


def materialized(system, town):
    projection = getattr(system, "physicalization", None)
    return bool(projection and projection.skeleton_for(town.uid))


def drink(system, npc, town, task):
    if npc.inventory.get(WATER, 0):
        item = system.registry.items.get(WATER) if system else None
        if item and use_flask(npc):
            npc.thirst = max(0, npc.thirst - int(item.hydration))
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
        if not plan or row.activity != "draw_water" or not any(
                p.uid == row.target_uid and (p.x,p.y) == (row.x,row.y) and _live_well(system,p)
                for p in plan.pieces):
            return False
    if row.phase == "drink":
        npc.thirst = max(0, npc.thirst - (45 if row.target_kind == "bank" else 55))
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
