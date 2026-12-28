"""Continuous clearance for the same solid cells used by tile pathfinding."""
from math import floor

from worldseed.core.coords import WorldPos
from worldseed.systems.resources import ACTOR_FOOT_RADIUS


def _contact(x, y, dx, dy, left, top, right, bottom):
    """Segment contact with an expanded footprint, including short sprint steps."""
    start, end = 0., 1.
    for pos, delta, low, high in ((x, dx, left, right), (y, dy, top, bottom)):
        if not delta:
            if pos <= low or pos >= high:
                return 1.
            continue
        a, b = (low-pos)/delta, (high-pos)/delta
        start, end = max(start, min(a,b)), min(end, max(a,b))
        if start >= end:
            return 1.
    # Old saves can touch a newly solid edge. Allow withdrawal or sliding,
    # while preventing a second input from crossing the blocking face.
    if not start and left < x < right and top < y < bottom:
        _, inward = min((x-left, dx), (right-x, -dx), (y-top, dy), (bottom-y, -dy))
        if inward <= 0:
            return 1.
    return max(0., start-1e-5)


def resident_at(sim, pos):
    """Only a materialized outdoor resident can occupy this cell."""
    actors = getattr(sim, "npcs", None)
    return actors is not None and any(n.uid not in sim.state.interior_actors
                                      for n in actors.nearby_npcs(pos, 0))


def sweep(sim, x, y, dx, dy, z, *, player=True, on_contact=None):
    """Check only cells touched by this segment. Trunks keep their round sweep."""
    if not dx and not dy:
        return 1.
    resources = getattr(sim, "resources", None)
    trunks = getattr(resources, "motion_fraction", None)
    safe = trunks(x, y, x+dx, y+dy, z) if trunks else 1.
    building = getattr(sim, "building", None)
    if not building or not safe:
        return safe

    radius = ACTOR_FOOT_RADIUS
    start = floor(x), floor(y)
    prepared = getattr(sim.world, "prepared_tile_at", None)
    physical = getattr(sim, "settlement_physicalization", None)
    clears = getattr(physical, "clears_natural_feature", None)
    contact = None
    for row in range(floor(min(y,y+dy)-radius), floor(max(y,y+dy)+radius)+1):
        for col in range(floor(min(x,x+dx)-radius), floor(max(x,x+dx)+radius)+1):
            if (col, row) == start:
                continue  # an old occupant can leave a newly solid cell
            pos = WorldPos(col, row, z)
            tile = prepared(pos) if prepared and not z else None
            ground = not tile or tile.terrain.passable or "water" in tile.terrain.tags
            solid = not building.passable(pos, ground)
            if not solid and resources and not z and (not prepared or tile):
                solid = (resources.blocks_movement(pos) and not (clears and clears(pos))
                         and resources.trunk_radius(pos) is None)
            if not solid and player:
                # Match navigation's occupied-cell contract. Moving residents
                # release their former square immediately through the index.
                solid = resident_at(sim, pos)
                nearby = getattr(sim.state.creatures, "near_rect", None)
                if not solid and nearby:
                    solid = any(c.hp > 0 for c in nearby(col, row, col, row, z))
            if solid:
                fraction = _contact(x, y, dx, dy, col-radius, row-radius, col+1+radius, row+1+radius)
                if fraction < safe:
                    safe, contact = fraction, pos
    if contact and on_contact:
        on_contact(contact)
    return safe
