"""Short public visits and ordinary paid service shifts inside real rooms."""
from worldseed.systems.interior_furnishing import furniture_base_piece
from worldseed.systems.npc_portals import SERVICE_FUNCTIONS

ACTIONS = {
    "tavern": ("joining a table", ("chair", "bench", "table", "counter")),
    "learn": ("studying", ("desk", "chair", "bench", "shelf")),
    "worship": ("praying", ("bench", "chair", "altar")),
    "heal": ("receiving care", ("hospital_bed", "chair", "bench", "bed")),
    "eat": ("buying food", ("stall", "counter", "table")),
    "commerce_buy": ("buying goods", ("stall", "counter", "table")),
    "commerce_sell": ("selling goods", ("stall", "counter", "table")),
    "market_shift": ("working", ("stall", "counter", "table")),
    "work": ("working", ("desk", "stall", "counter", "table", "chair")),
    "wait": ("waiting for work", ("bench", "chair")),
}


def visit_action(npc, building_id, function, task):
    if task.get("kind") == "wait":
        return "wait" if task.get("reason") == "work" and npc.workplace_id == building_id else ""
    if task.get("kind") != "perform":
        return ""
    action = task.get("action", "")
    if action == "work" and npc.workplace_id == building_id:
        return action
    return action if function in SERVICE_FUNCTIONS.get(action, ()) else ""


def standing_points(fixture):
    x, y = fixture.x + fixture.w//2, fixture.y + fixture.h//2
    return ((x, fixture.y+fixture.h+350), (fixture.x+fixture.w+350, y),
            (x, fixture.y-350), (fixture.x-350, y))


def free_spot(actors, actor, point, gap=850):
    x, y = point
    for other in actors:
        if other is actor:
            continue
        if abs(other.x-x) < gap and abs(other.y-y) < gap:
            return False
        if other.target_x is not None and other.target_y is not None:
            if abs(other.target_x-x) < gap and abs(other.target_y-y) < gap:
                return False
    return True


def household_spot(system, plan, actor, preferred, candidates):
    """Use a real free approach to the assigned bed or an available chair."""
    from worldseed.systems.interiors import position_clear
    actors = [a for _, a in system.actors_in_space(plan.uid)]
    exits = [p for _, p in system.exits(plan)]
    for item in (preferred, *[f for f in candidates if f is not preferred]):
        target = system.fixture_target(plan, item)
        for point in (target, *standing_points(item)):
            if (not point or not free_spot(actors, actor, point, gap=670)
                    or any(abs(x-point[0])+abs(y-point[1]) < 950 for x, y in exits)
                    or not position_clear(plan, *point)):
                continue
            return point
    return None


def _places(system, plan, actor, action):
    from worldseed.systems.interiors import position_clear
    actors = [a for _, a in system.actors_in_space(plan.uid)]
    doors = [point for _, point in system.exits(plan)]
    _, words = ACTIONS[action]
    candidates = []
    for fixture in plan.furniture:
        name = furniture_base_piece(fixture.piece_id)
        ranks = [i for i, word in enumerate(words) if word in name]
        if ranks:
            points = standing_points(fixture)
            if action=="tavern" and min(ranks)<=1:
                # A single place per chair, preferring its table-facing edge.
                from .trade_interiors import orientation
                start = (-orientation(plan,fixture))%4
                points = points[start:]+points[:start]
                points = [p for p in points if position_clear(plan,*p,radius=300)][:1]
            candidates.extend((min(ranks), x, y) for x, y in points)
    for room in plan.rooms:
        if ":wing:" in room.uid or (not room.uid.endswith(":hall") and
                any(w in room.name.lower() for w in ("bed", "store", "stock", "private"))):
            continue
        r = room.rect
        for fx, fy in ((2, 2), (1, 2), (3, 2), (2, 1), (2, 3), (1, 1), (3, 1), (1, 3), (3, 3)):
            candidates.append((8, r.x+r.w*fx//4, r.y+r.h*fy//4))
    candidates.sort(key=lambda row: (row[0], abs(row[1]-actor.x)+abs(row[2]-actor.y)))
    for _, x, y in candidates:
        if (any(abs(x-a)+abs(y-b) < 1800 for a,b in doors)
                or not free_spot(actors, actor, (x, y), gap=1150)
                or not position_clear(plan, x, y, radius=300)):
            continue
        yield x, y


def guest_seat(plan, actor):
    if (getattr(actor,"action","").partition(" (")[0] in
            ("at the inn","drinking ale","socializing","playing dice","eating") and not actor.waypoints):
        for f in plan.furniture:
            if f.piece_id not in {"core:chair_piece","core:bench_piece"}:
                continue
            if (actor.x,actor.y) in standing_points(f):
                return f


# Same shift as the visible chair. Keep the collision and arrival points on the floor.
SEAT_LIP = ((0,830),(-610,0),(0,-520),(610,0))


def guest_feet(plan, actor):
    from .trade_interiors import orientation
    if seat := guest_seat(plan,actor):
        dx,dy = SEAT_LIP[orientation(plan,seat)]
        return seat.x+seat.w//2+dx, seat.y+seat.h//2+dy+300
    return actor.x,actor.y


def tick(system, npc, plan, actor, town, minute):
    """Reach the assigned place, then use the existing task timer and effects."""
    if not npc.tasks or town is None:
        return False
    task = npc.tasks[0]
    if task.get("visit_property") != plan.building_id:
        return False
    action = visit_action(npc, plan.building_id, plan.function, task)
    if not action:
        return False
    actor.action = ACTIONS[action][0]
    if actor.target_x is None or actor.target_y is None:
        for point in _places(system, plan, actor, action):
            system._household_route(plan, actor, point)
            if actor.waypoints or (actor.x, actor.y) == point:
                actor.target_x, actor.target_y = point
                break
        else:
            # No room for another customer. Retain cargo and retry outside.
            task.pop("visit_property", None)
            npc.tasks.insert(0, dict(kind="move", x=plan.exterior_x, y=plan.exterior_y,
                                     z=plan.exterior_z, physical_path=True,
                                     commerce_task=bool(task.get("commerce_task"))))
            return False
    system._walk_inside(npc, plan, actor)
    if actor.waypoints:
        return True
    if max(abs(actor.x-actor.target_x), abs(actor.y-actor.target_y)) > 200:
        actor.target_x = actor.target_y = None
        return True
    system.sim.npcs.execute_tick(npc, town, minute, system.sim.player_pos, visit=True)
    return True
