"""Outdoor route preferences. Access, crossing condition and occupants stay live."""
from __future__ import annotations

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
