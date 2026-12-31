"""Approaches to real settlement portals. Queue membership is the current walk.

A waiting actor keeps its exact work, delivery or service task. Waiting places
are ordinary prepared street cells, never a second building or reservation.
"""
from worldseed.core.coords import WorldPos
from worldseed.systems import walking

PORTAL_KEYS = ("interior_home_door_uid", "interior_work_door_uid",
               "interior_storage_door_uid", "interior_visit_door_uid")
SERVICE_FUNCTIONS = {
    "tavern": ("inn",),
    "learn": ("archive", "school"), "heal": ("clinic",), "worship": ("shrine",),
    "eat": ("market",), "market_shift": ("market",),
    "commerce_sell": ("market",), "commerce_buy": ("market",),
}
CARDINAL = ((0, -1), (-1, 0), (1, 0), (0, 1))


def door_key(task):
    return next((key for key in PORTAL_KEYS if task.get(key)), "")


def allowed(ai, npc, door, minute):
    if not door or door.role != "entrance" or door.z != npc.z:
        return False
    if (door.property_id not in {npc.workplace_id, npc.home_id}
            and door.access != "public" and not ai.property_security.authorized_actor(door, npc.uid)):
        return False
    return not ai.property_security.blocks_actor(WorldPos(door.x, door.y, door.z), npc.uid, minute)


def _distance(npc, pos):
    return abs(npc.x-pos.x) + abs(npc.y-pos.y)


def _line(ai, npc, point, uid):
    for other in ai.nearby_npcs(point, 7):
        if other.uid == npc.uid or ai._inside(other) or not other.tasks:
            continue
        walk = other.tasks[0]
        if walk.get("kind") == "move" and any(walk.get(k) == uid for k in PORTAL_KEYS):
            yield other, walk


def choose(ai, npc, shell, minute, task=None):
    """Balance only doors to this property. Avoid a switch on every crossing."""
    chosen = (task or {}).get("_approach")
    choices = []
    for uid in shell.door_uids:
        door = ai.property_security.door_by_id(uid)
        if not door or door.property_id != shell.uid or not allowed(ai, npc, door, minute):
            continue
        p = ai.settlement_physicalization.frontage_for(shell.uid, uid)
        if not p or _distance(door, p) != 1 or not ai._walk_cost(npc, p, minute):
            continue
        distance = _distance(npc, p)
        if len(shell.door_uids) == 1:
            # Traffic cannot change the only choice. approach() still checks
            # queue order and occupancy before anyone actually steps inside.
            return distance if distance else -100, uid, p
        crowded = walking.traffic(ai.state, ai, p, 0, npc.uid)[0]
        queued = sum(1 for _ in _line(ai, npc, p, uid))
        score = distance + 5*queued + 6*bool(crowded)
        if uid == chosen:
            score -= 4
            if task.get("_route_failures"):
                score += 12
        # Give priority to someone already standing on the actual landing.
        choices.append((score if distance else -100, uid, p))
    return min(choices) if choices else None


def _wait_position(ai, npc, centre, minute, radius, avoid=()):
    """Spread waiting people around a clear apron with no standing on doors."""
    physical = ai.settlement_physicalization
    occupied, merging = walking.traffic(ai.state, ai, centre, radius, npc.uid)
    busy = occupied | merging | set(avoid)
    for other in ai.nearby_npcs(centre, radius+2):
        if other.uid != npc.uid and not ai._inside(other) and other.tasks:
            task = other.tasks[0]
            if task.get("_stage"):
                busy.add(tuple(task["_stage"]))
            if task.get("kind") == "move":
                busy.add((task.get("x"), task.get("y")))
    options = []
    for dx in range(-radius, radius+1):
        for dy in range(-radius, radius+1):
            distance = abs(dx)+abs(dy)
            if not 2 <= distance <= radius:
                continue
            p = centre.moved(dx, dy)
            if (p.x, p.y) in busy:
                continue
            cell = physical.cell_at(p)
            if cell and (cell.structure_piece_role or cell.fixture_piece_id or cell.crossing_id):
                continue
            if not ai._walk_cost(npc, p, minute):
                continue
            if by_door(physical, p):
                continue
            # Prefer open verges and leave an empty tile between waiting actors.
            near = sum((p.x+x, p.y+y) in busy for x, y in CARDINAL)
            score = near*4 + 3*bool(cell and cell.road_ids) + _distance(npc, p)
            options.append((score, distance, p.y, p.x, p))
    return min(options)[-1] if options else None


def by_door(physical, pos):
    read = getattr(physical, "door_at", None)
    return bool(read and any(getattr(read(pos.moved(dx, dy)), "structure_piece_role", "") == "entrance"
                             for dx, dy in CARDINAL))


def clear_waiter(ai, npc, minute):
    """A timed waiting period need not be spent on a doorway or busy lane."""
    task = npc.tasks[0]
    if task.get("kind") != "wait" or task.get("_moved_aside") or ai._protected_plan(npc):
        return
    physical = ai.settlement_physicalization
    if not getattr(physical, "door_at", None):
        return
    here = WorldPos(npc.x, npc.y, npc.z)
    if not by_door(physical, here):
        neighbours = [n for n in ai.nearby_npcs(here, 1) if not ai._inside(n)]
        if len(neighbours) < 3:
            return
    spot = _wait_position(ai, npc, here, minute, 4)
    if spot:
        task["_moved_aside"] = True
        npc.tasks.insert(0, dict(kind="move", x=spot.x, y=spot.y, z=spot.z,
                                 physical_path=True, exact=True, clear_frontage=True))


def resume_service(ai, npc, town, minute):
    """Bring a saved street-side lesson or shift through its proper door."""
    task = npc.tasks[0]
    if (task.get("kind") != "perform" or task.get("action") not in {"work", "learn", "worship", "heal"}
            or not task.get("schedule_goal") or task.get("visit_property")
            or task.get("storage_task") or task.get("profession_task") or not ai.interiors
            or not ai.property_security or getattr(ai.world, "settlement_plan_version", 0) < 14):
        return
    here = WorldPos(npc.x, npc.y, npc.z)
    if not by_door(ai.settlement_physicalization, here):
        return
    walk = dict(kind="move", x=npc.x, y=npc.y, z=npc.z, schedule_goal=task["schedule_goal"])
    npc.tasks.insert(0, walk)
    plan_visit(ai, npc, town, minute)
    if npc.tasks and npc.tasks[0] is walk and not door_key(walk):
        npc.tasks.pop(0)


def _reset_path(task):
    for key in ("_local_path", "_local_path_goal", "_yield_until", "_queue_tries", "_route_failures"):
        task.pop(key, None)


def approach(ai, npc, task, minute):
    """Return the next physical walk goal, or None to hold in a waiting bay."""
    key = door_key(task)
    goal = WorldPos(int(task["x"]), int(task["y"]), int(task.get("z", npc.z)))
    if not key or not getattr(ai.settlement_physicalization, "shell_for_building", None):
        return goal
    if getattr(ai.world, "settlement_plan_version", 0) < 14:
        return goal
    old = ai.property_security.door_by_id(task[key])
    shell = ai.settlement_physicalization.shell_for_building(old.property_id) if old else None
    if not shell:
        return goal
    selection = choose(ai, npc, shell, minute, task)
    if not selection:
        # A closed public building cannot be entered by obtaining a queue slot.
        if key == "interior_visit_door_uid":
            defer_visit(ai, npc, minute)
            return None
        return goal
    _, uid, point = selection
    if task.get("_approach") != uid:
        task.update(_approach=uid)
        _reset_path(task)
        task.pop("_stage", None)
    task.update(x=point.x, y=point.y, z=point.z, exact=True, physical_path=True)
    task[key] = uid
    distance = _distance(npc, point)
    if distance > 6:
        return point
    ticket = task.setdefault("_door_since", minute)
    older = any((walk.get("_door_since", minute), other.uid) < (ticket, npc.uid)
                for other, walk in _line(ai, npc, point, uid)
                if _distance(other, point) <= 6 and not walk.get("_route_failures"))
    if not distance or not older:
        if task.pop("_stage", None):
            _reset_path(task)
        return point
    stage = task.get("_stage")
    spot = WorldPos(*stage, point.z) if stage else None
    if not spot or not ai.movement_passable(npc, spot, minute):
        spot = _wait_position(ai, npc, point, minute, 4)
        if not spot:
            return None
        task["_stage"] = [spot.x, spot.y]
        _reset_path(task)
    if (spot.x, spot.y) == (npc.x, npc.y):
        npc.routine_phase = "waiting_for_door"
        task.pop("_local_path", None)
        return None
    return spot


def defer_visit(ai, npc, minute):
    """Keep paid cargo while the market is shut. Drop discretionary visits."""
    task = npc.tasks[0]
    if task.get("commerce_task"):
        _reset_path(task)
        task["_closed_until"] = minute+15
        npc.routine_phase = "waiting_for_door"
        here = WorldPos(npc.x, npc.y, npc.z)
        if by_door(ai.settlement_physicalization, here):
            spot = _wait_position(ai, npc, here, minute, 4)
            if spot:
                npc.tasks.insert(0, dict(kind="move", x=spot.x, y=spot.y, z=spot.z,
                                         physical_path=True, exact=True, clear_frontage=True))
    elif not ai._protected_plan(npc):
        npc.tasks = [dict(kind="wait", duration_minutes=15, reason="closed",
                          schedule_goal=task.get("schedule_goal", ""))]


def plan_visit(ai, npc, town, minute):
    """Upgrade scheduled service walks, including walks from an older save."""
    task = npc.tasks[0]
    if (len(npc.tasks) < 2 or door_key(task) or task.get("clear_frontage")
            or task.get("reservation_uid") or task.get("storage_task")
            or not ai.interiors or not ai.property_security
            or getattr(ai.world, "settlement_plan_version", 0) < 14):
        return
    service = npc.tasks[1]
    # Attended street stalls already have an exact walk on a prepared market parcel.
    # Redirecting to the main hall would strand the customer at a different shop.
    if service.get("street_counter"):
        return
    action = service.get("action") if service.get("kind") == "perform" else ""
    workplace = action == "work" or (service.get("kind") == "wait" and service.get("reason") == "work")
    functions = SERVICE_FUNCTIONS.get(action)
    physical = ai.settlement_physicalization
    if (not workplace and not functions) or not getattr(physical, "shell_for_building", None):
        return
    if workplace:
        shells = [physical.shell_for_building(npc.workplace_id)]
    else:
        skeleton = physical.skeleton_for(town.uid)
        if not skeleton:
            return
        sites = [s for s in skeleton.structures if s.function in functions and not s.destroyed]
        sites.sort(key=lambda s: (s.uid != npc.workplace_id, functions.index(s.function), s.uid))
        shells = [physical.shell_for_building(s.uid) for s in sites]
        if functions == ("market",):
            # One authoritative street market per town. A secondary exit
            # of that same building is valid, a different bazaar is not.
            point = getattr(physical, "market_points", {}).get(town.uid)
            if point:
                shells = [s for s in shells if s and physical.frontage_for(s.uid) == point]
    for shell in shells:
        if shell and shell.door_uids:
            task["interior_visit_door_uid"] = shell.door_uid
            if choose(ai, npc, shell, minute):
                return
    if task.pop("interior_visit_door_uid", None):
        defer_visit(ai, npc, minute)
