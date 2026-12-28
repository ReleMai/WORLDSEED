"""One-time refit on entry to an untouched, unoccupied settlement floor."""
from dataclasses import replace

from worldseed.systems.interior_access import approaches_clear
from worldseed.systems.interior_expansion import align_entry, expand_rooms, identify_workshop, station_bay
from worldseed.systems.interior_furnishing import (
    _slot_positions, fixture_slot_candidates, furnish_plan, furnishing_catalog,
    slot_placement_clear,
)
from worldseed.systems.interior_templates import rooms_for_profile


def _known_floor(old, plan):
    """Retain only fully covered patches inside the *same* previously seen room.

    Props and wall segments changed location. Reobserve those on entry rather
    than displaying stale furniture or disclosing a new wing through memory.
    """
    from worldseed.systems.interior_visibility import DETAIL_GRID, remembered_floor_rects

    # Union strips first. Rounding each old tile inward separately would
    # leave a checkerboard of thousands of tiny gaps in continuous terrain.
    step = DETAIL_GRID
    strips = [0] * ((old.height+step-1)//step)
    for a, b, c, d in remembered_floor_rects(old):
        start, end = a//step, (c+step-1)//step
        bits = (1 << end) - (1 << start)
        for y in range(b//step, (d+step-1)//step):
            strips[y] |= bits

    def axis(origin, size, dest, extent):
        for n in range((dest+step-1)//step, (dest+extent)//step):
            low = origin*extent + (n*step-dest)*size
            high = low + step*size
            yield n, low//(step*extent), (high+step*extent-1)//(step*extent)

    masks = {}
    columns = (plan.width+499)//500
    for before, after in zip(old.rooms, plan.rooms):
        a, b = before.rect, after.rect
        probes = [(x, (1 << right) - (1 << left))
                  for x, left, right in axis(a.x, a.w, b.x, b.w)]
        for y, top, bottom in axis(a.y, a.h, b.y, b.h):
            known = strips[top]
            for row in strips[top+1:bottom]:
                known &= row
            if not known:
                continue
            for x, bits in probes:
                if known & bits == bits:
                    cell = (y//4)*columns + x//4
                    masks[cell] = masks.get(cell, 0) | (1 << (4*(y%4)+x%4))
    plan.explored_cells = sorted(i for i, mask in masks.items() if mask == 65535)
    plan.explored_detail = {str(i): mask for i, mask in masks.items() if mask != 65535}


def _original_room(plan, item):
    """Reject manually moved pieces, even if ownership changed later."""
    room = next((r for r in plan.rooms if r.rect.contains(item.x+item.w//2, item.y+item.h//2)), None)
    if room is None or item.owner_uid == "player":
        return None
    if item.source_uid:
        if item.uid not in (item.source_uid, "storage-furniture:"+item.source_uid):
            return None
        points = ((x, y) for uid, _, x, y in fixture_slot_candidates(
            plan, item.piece_id, width=item.w, depth=item.h) if uid == room.uid)
    else:
        prefix = plan.uid + ":furnishing:" + room.uid + ":"
        slot = item.uid.removeprefix(prefix)
        catalog = furnishing_catalog()
        if slot not in catalog["slots"]:
            return None
        points = _slot_positions(plan, room, catalog, slot, item.w, item.h)
    return room.uid if (item.x, item.y) in points else None


def _seat(plan, item, preferred):
    rooms = {room.uid: room.rect for room in plan.rooms}
    candidates = fixture_slot_candidates(plan, item.piece_id, preferred, width=item.w, depth=item.h)
    for uid, anchor, x, y in sorted(candidates, key=lambda row: row[0] != preferred):
        rect = rooms[uid]
        if not (rect.x+400 <= x <= rect.x+rect.w-item.w-400 and
                rect.y+400 <= y <= rect.y+rect.h-item.h-400):
            continue
        moved = replace(item, x=x, y=y)
        if slot_placement_clear(plan, moved):
            plan.furniture.append(moved)
            return True
    return False


def refit_unoccupied(old, shell, profile, registry):
    """Propose a detached layout. Nothing is installed if a single check fails."""
    if (old.version != 4 or old.floor_count != 1 or old.floor_index or old.stairs or old.piles
            or old.owner_uid == "player" or old.layout_id != profile["id"]
            or old.furnishing_version != 2 or len(old.furniture) > 64):
        return None
    sources = [r for r in old.rooms if not r.uid.startswith(old.uid+":")]
    original = rooms_for_profile(old.uid, profile, old.width, old.height, sources)
    if original != (old.rooms, old.walls, (old.entry_x, old.entry_y)):
        return None
    plan = replace(old, furniture=[], observed_objects=[], observed_walls=[],
                   explored_cells=[], explored_detail={})
    if not expand_rooms(plan, profile, shell.footprint, sources):
        return None
    align_entry(plan, shell)
    station, bay = station_bay(plan, old.furniture)
    for item in old.furniture:
        room = _original_room(old, item)
        if room is None or not _seat(plan, item, bay if item.uid == station else room):
            return None
    identify_workshop(plan, station, bay)
    furnish_plan(plan, registry, wings_only=True)
    if not approaches_clear(plan):
        return None
    _known_floor(old, plan)
    return plan
