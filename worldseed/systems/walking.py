"""Outdoor route preferences. Access, crossing condition and occupants stay live."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.systems.state import pos_key


ROAD_COST = 8


def crossing_mode(physical, planner, pos, minute):
    """A damaged span loses its override even before the next materialization."""
    lookup = getattr(physical, "crossing_at", None)
    crossing = lookup(pos) if lookup and not pos.z else None
    if not crossing or crossing.kind not in ("bridge", "ford"):
        return ""
    check = getattr(planner, "crossing_blocked", None)
    closed = (check(crossing.route_id, crossing.uid, minute) if check
              else getattr(crossing, "blocked", False))
    return "" if closed else crossing.kind


def built_bridge(building, pos):
    lookup = getattr(building, "structure_at", None)
    structure = lookup(pos) if lookup else None
    if not structure:
        return False
    definition = building.registry.structures[structure.structure_id]
    return definition.passable and "bridge" in definition.tags


def wet_ground(building, start, minute):
    """One local weather observation per search, never per A* expansion."""
    weather = getattr(building, "weather", None)
    if start.z or weather is None:
        return False
    sample = weather.at(minute, start.x, start.y)
    return sample.get("wetness", 0) >= 50


def traffic(state, actors, origin, radius, walker=""):
    """Snapshot nearby occupants and intended next steps for one search."""
    occupied, merging = set(), set()
    interiors = getattr(state, "interior_actors", {})
    if actors:
        if walker:
            player = getattr(actors, "outdoor_player", None)
            point = player() if player else None
            if (point and point.z == origin.z and abs(point.x-origin.x) <= radius
                    and abs(point.y-origin.y) <= radius):
                occupied.add((point.x, point.y))
        for actor in actors.nearby_npcs(origin, radius):
            if actor.uid == walker or actor.uid in interiors:
                continue
            occupied.add((actor.x, actor.y))
            # A player's approach must not infer another actor's intentions.
            if walker and actor.tasks:
                route = actor.tasks[0].get("_local_path")
                if route:
                    merging.add(tuple(route[0]))
    near = getattr(getattr(state, "creatures", None), "near_rect", None)
    if near:
        for animal in near(origin.x-radius, origin.y-radius, origin.x+radius, origin.y+radius, origin.z):
            if animal.hp > 0:
                occupied.add((animal.x, animal.y))
    return occupied, merging


def destinations(actors, npc, target):
    """Only local scheduled walks compete for a place to stand."""
    return {(n.tasks[0].get("x"), n.tasks[0].get("y")) for n in actors.nearby_npcs(target, 40)
            if n.uid != npc.uid and n.tasks and n.tasks[0].get("kind") == "move"}


def stand_near(actors, npc, target, minute):
    """Pick a walkable verge so waiting, studying and watch duty leave doors clear."""
    physical = actors.settlement_physicalization
    if not getattr(physical, "cell_at", None):
        return target
    choices = []
    busy = destinations(actors, npc, target)
    drill = target in getattr(physical,"drill_posts",{}).get(getattr(npc,"settlement_id",""),())
    for dx,dy in ((0,-1),(-1,0),(1,0),(0,1),(-1,-1),(-1,1),(1,-1),(1,1),(0,-2),(0,2),(-2,0),(2,0)):
        p = target.moved(dx, dy)
        if (p.x,p.y) in busy or not actors.movement_passable(npc, p, minute):
            continue
        cell = physical.cell_at(p)
        if cell and (cell.structure_piece_role or cell.fixture_piece_id or cell.crossing_id):
            continue
        # Avoid queueing on a second doorway or pen gate.
        if any(getattr(physical.cell_at(p.moved(x,y)), "structure_piece_role", "")
               in {"entrance", "pen_gate"} for x,y in ((0,-1),(-1,0),(1,0),(0,1))):
            continue
        # A drill only awards practice and plays its swing from a cardinal
        # neighbor. Prefer a side strike so the model cannot obscure the guard.
        if drill:
            rank = 2 if abs(dx)+abs(dy)>1 else int(dy!=0)
        else:
            rank = bool(cell and cell.road_ids)
        choices.append((rank, abs(dx)+abs(dy),
                        abs(p.x-npc.x)+abs(p.y-npc.y), p.y, p.x, p))
    if not choices and drill:
        return WorldPos(npc.x,npc.y,npc.z)  # Stand watch. A full yard offers no practice.
    return min(choices)[-1] if choices else target


def ground_cost(state, physical, pos, tags, crossing, wet=False):
    """Preference units, independent of movement speed and the simulation clock."""
    key = pos_key(pos.x, pos.y, pos.z)
    fire = getattr(state, "fires", {}).get(key)
    if fire and fire.intensity > 0:
        return 0
    fluid = getattr(state, "fluids", {}).get(key)
    if crossing == "bridge":
        return ROAD_COST
    if crossing == "ford":
        return 16
    if fluid and fluid.amount >= 220:
        return 0
    if "water" in tags or (fluid and fluid.amount >= 120):
        return 28
    cell_at = getattr(physical, "cell_at", None)
    if cell_at and not pos.z and getattr(cell_at(pos), "road_ids", ()):
        return ROAD_COST
    if "wetland" in tags:
        return 24 if wet else 18
    if "rock" in tags or "vegetation" in tags or "farm" in tags:
        return 14
    return 12 if wet and "soil" in tags else 10
