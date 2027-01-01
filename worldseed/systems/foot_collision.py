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


# Feet contact the part of the prop resting on the ground. Wide tables and
# racks span their cell but leave room behind their raised tops.
_BASES = {
    'core:bed': (0.,.22,1.,.89),
    'core:workbench': (0.,.3,1.,.86),
    'core:drying_rack': (0.,.42,1.,.77),
    'core:campfire': (.18,.33,.82,.86),
    'core:stone_hearth': (.05,.22,.95,.91),
    'core:support_beam': (.37,.39,.63,.72),
    'core:storage_basket': (.18,.36,.82,.86),
    'core:wood_storage_box': (.17,.53,.83,.94),
    'core:wood_chest': (.13,.49,.87,.93),
}


def footprint(sim, pos):
    """Normalized bases. Raised art never blocks at its canopy or parapet."""
    physical = getattr(sim, 'settlement_physicalization', None)
    if not physical or pos.z:
        return (0.,0.,1.,1.)
    shell = getattr(physical, 'shell_at', lambda p: None)(pos)
    if shell:
        # Recess the exposed timber of exterior walls by the foot radius.
        # Boots can brush the wing from the lane but their centre still
        # cannot enter a single solid cell. Keep thresholds and party walls.
        if ((pos.x,pos.y) not in getattr(shell, 'entrances', ()) and
                (pos.x,pos.y) != getattr(shell, 'entrance', None) and getattr(shell, 'footprint', ())):
            x,y=pos.x,pos.y
            radius=ACTOR_FOOT_RADIUS
            cells=shell.footprint
            return (0. if (x-1,y) in cells else radius,
                    0. if (x,y-1) in cells else radius,
                    1. if (x+1,y) in cells else 1.-radius,
                    1. if (x,y+1) in cells else 1.-radius)
        return (0.,0.,1.,1.)
    if getattr(physical, 'board_at', lambda p: None)(pos):
        return (.12,.41,.88,.68)
    cell = getattr(physical, 'cell_at', lambda p: None)(pos)
    content = (getattr(cell,'structure_piece_id','') or getattr(cell,'fixture_piece_id',''))
    if not content:
        placed = getattr(sim.building, 'structure_at', lambda p:None)(pos)
        content = getattr(placed,'structure_id','')
    if not content:
        # Property crates are stand-alone containers, not built structures.
        vessel = getattr(sim.building,'container_at',lambda p:None)(pos)
        if vessel and not getattr(vessel,'interior_space_id',''):
            content = getattr(vessel,'source_id','')
    if not content:
        return (0.,0.,1.,1.)
    if content in ("core:training_dummy", "core:archery_target"):
        # The mannequin rises above its timber base. Keep the approach clear
        # on both sides but leave headroom behind it for a full actor sprite.
        return (.11, -.24, .89, .96)
    if content in _BASES:
        return _BASES[content]
    if any(key in content for key in ('rampart','palisade','wall','fence','rail')):
        def joins(dx,dy):
            other = physical.cell_at(pos.moved(dx,dy))
            name = getattr(other,'structure_piece_id','') or ''
            return any(part in name for part in ('rampart','palisade','wall','gate','fence','rail'))
        west, east, north, south = joins(-1,0),joins(1,0),joins(0,-1),joins(0,1)
        if west or east or north or south:
            margin = .35 if 'fence' in content or 'rail' in content else .22
            return (0. if west else margin, 0. if north else margin,
                    1. if east else 1.-margin, 1. if south else 1.-margin)
        return (0.,0.,1.,1.)
    if any(key in content for key in ('lamp','torch','sign','post','banner')):
        return (.39,.4,.61,.72)
    if any(key in content for key in ('well','bench','crate','barrel','pile','chair','chest','anvil','table')):
        return (.15,.25,.85,.86)
    if 'gate' in content or 'door' in content or 'bridge' in content:
        return (0.,0.,1.,1.)
    return (.06,.1,.94,.94)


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
    last = floor(max(y,y+dy)+radius)
    for row in range(floor(min(y,y+dy)-radius), floor(max(y,y+dy)+radius+.24)+1):
        for col in range(floor(min(x,x+dx)-radius), floor(max(x,x+dx)+radius)+1):
            pos = WorldPos(col, row, z)
            if row > last:
                cell = getattr(physical, "cell_at", lambda _: None)(pos)
                if getattr(cell, "fixture_piece_id", "") not in ("core:training_dummy", "core:archery_target"):
                    continue
            tile = prepared(pos) if prepared and not z else None
            ground = not tile or tile.terrain.passable or "water" in tile.terrain.tags
            solid = not building.passable(pos, ground)
            bounds = (0.,0.,1.,1.)
            if solid and ground:
                if player and physical:
                    from worldseed.systems.ground_floor import walk_in_door
                    uid = walk_in_door(sim, WorldPos(*start,z), pos)
                    if uid:
                        # Both jambs stay solid. Entry itself checks the live lock.
                        offset = (x-col if col == start[0] else y-row)
                        if .15 <= offset <= .85 and not sim.property_security.blocks_player(pos):
                            continue
                bounds = footprint(sim, pos)
            if not solid and resources and not z and (not prepared or tile):
                obstacle = resources.obstacle_bounds(pos)
                if obstacle is not None and not (clears and clears(pos)):
                    solid = True
                    bounds = obstacle
            if not solid and player:
                solid = resident_at(sim, pos)
                if solid and physical:
                    bounds = (.27,.25,.73,.8)
                nearby = getattr(sim.state.creatures, "near_rect", None)
                if not solid and nearby:
                    solid = any(c.hp > 0 for c in nearby(col, row, col, row, z))
            if solid:
                if (col,row) == start and bounds == (0.,0.,1.,1.):
                    continue  # an old occupant can leave a newly solid cell
                left, top, right, bottom = bounds
                fraction = _contact(x, y, dx, dy, col+left-radius, row+top-radius,
                                    col+right+radius, row+bottom+radius)
                if fraction < safe:
                    safe, contact = fraction, pos
    if contact and on_contact:
        on_contact(contact)
    return safe
