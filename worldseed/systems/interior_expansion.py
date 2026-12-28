"""Settlement rooms fitted to the prepared exterior, including its side bays.

V5 keeps original space, room and fixture IDs. The ground and upper floors
share the same outlines. Unfamiliar non-rectilinear shapes keep v4 geometry.
"""
from __future__ import annotations

from worldseed.systems.interior_state import InteriorRect, InteriorRoom
from worldseed.systems.interior_templates import rooms_for_profile


def floor_voids(plan):
    """Missing corners outside the v5 room envelope, in indoor units."""
    if getattr(plan, "version", 0) != 5:
        return ()
    voids = []
    for room in plan.rooms:
        if not room.uid.startswith(plan.uid + ":wing:"):
            continue
        rect = room.rect
        if rect.y:
            voids.append(InteriorRect(rect.x, 0, rect.w, rect.y))
        bottom = rect.y + rect.h
        if bottom < plan.height:
            voids.append(InteriorRect(rect.x, bottom, rect.w, plan.height - bottom))
    return tuple(voids)


def _outline(cells):
    """Find a continuous full-height core with zero to two rectangular bays."""
    if not cells:
        return None
    left, top = min(x for x, y in cells), min(y for x, y in cells)
    cols = max(x for x, y in cells) - left + 1
    rows = max(y for x, y in cells) - top + 1
    if not (3 <= cols <= 32 and 3 <= rows <= 32):
        return None
    by_column = [set() for _ in range(cols)]
    for x, y in cells:
        by_column[x-left].add(y-top)
    core = [i for i, column in enumerate(by_column) if len(column) == rows]
    if len(core) < 3 or len(core) != core[-1] - core[0] + 1:
        return None
    wings = []
    for side, columns in (("west", by_column[:core[0]]), ("east", by_column[core[-1]+1:])):
        if not columns:
            continue
        span = columns[0]
        if (len(span) < 2 or span != set(range(min(span), max(span)+1))
                or any(column != span for column in columns)):
            return None
        wings.append((side, min(span), max(span)+1))
    return cols, rows, core[0], core[-1]+1, wings


def expand_rooms(plan, profile, cells, source_rooms=()):
    """Apply only before placing new furniture, never on inspection."""
    shape = _outline(cells)
    if shape is None:
        return False
    cols, rows, first, last, wings = shape
    if not plan.floor_index:
        # A 20% longer stride in each dimension, even in the main house.
        # Keep the persisted 500-unit discovery grid within 4096 cells.
        width = min(32000, max(plan.width * 6 * cols // (5 * (last-first)),
                               3400 * cols if wings else 0))
        height = min(32000, plan.height * 6 // 5)
    else:
        width, height = plan.width, plan.height
    start, end = width * first // cols, width * last // cols
    rooms, walls, (x, y) = rooms_for_profile(plan.uid, profile, end-start, height, source_rooms)
    for room in rooms:
        rect = room.rect
        # Extend the end rooms to the wing boundary. Their shared edge
        # determines both the jamb location and the protected walking apron.
        if first and rect.x == 250:
            rect.x = 0
            rect.w += 250
        if last < cols and rect.x + rect.w == end-start-250:
            rect.w += 250
        rect.x += start
    for wall in walls:
        wall.x += start
    for side, top, bottom in wings:
        west = side == "west"
        seam = start if west else end
        a, b = height * top // rows, height * bottom // rows
        wing = InteriorRect(0 if west else end, a, start if west else width-end, b-a)
        if wing.w < 2600 or wing.h < 3600:
            return False
        # Prefer a public entrance to the bay. A common wall between two
        # small rooms cannot be used as the midpoint of a doorway.
        choices = []
        for room in rooms:
            rect = room.rect
            if (rect.x if west else rect.x+rect.w) != seam:
                continue
            lo, hi = max(rect.y, a), min(rect.y+rect.h, b)
            if hi-lo >= 2450:
                choices.append((room.uid.endswith(":hall"), hi-lo, (hi+lo)//2))
        if not choices:
            return False
        _, _, mid = max(choices)
        edge = seam if west else seam-180
        walls.remove(InteriorRect(edge, 0, 180, height))
        walls.extend((InteriorRect(edge, 0, 180, mid-900),
                      InteriorRect(edge, mid+900, 180, height-mid-900),
                      InteriorRect(0 if west else width-180, a, 180, b-a),
                      InteriorRect(wing.x, a, wing.w, 180),
                      InteriorRect(wing.x, b-180, wing.w, 180)))
        rooms.append(InteriorRoom(plan.uid + ":wing:" + side, "West storeroom" if west else
                                  "East storeroom", wing))
    plan.width, plan.height, plan.version = width, height, 5
    plan.rooms, plan.walls = rooms, walls
    plan.entry_x, plan.entry_y = x + start, y
    return True


def align_entry(plan, shell):
    """Place the landing at the actual threshold before fitting the room."""
    if not getattr(shell, "door_uids", ()) or not shell.entrance:
        return
    from worldseed.systems.ground_floor import outward
    from worldseed.systems.interiors import position_clear
    left, top, right, bottom = shell.bounds
    dx, dy = outward(shell, shell.entrance)
    x, y = shell.entrance
    u = round((x-left+.5+dx*.5)*plan.width/(right-left+1)) - dx*700
    v = round((y-top+.5+dy*.5)*plan.height/(bottom-top+1)) - dy*700
    for slide in (0, 400, -400, 800, -800, 1200, -1200):
        point = u+dy*slide, v+dx*slide
        if position_clear(plan, *point, radius=440):
            plan.entry_x, plan.entry_y = point
            return


def station_bay(plan, pieces):
    """Offer an existing station the largest available bay."""
    from worldseed.systems.workshops import STATION_PIECE_ALIASES
    for piece in pieces:
        if piece.piece_id in STATION_PIECE_ALIASES and not any(
                word in piece.piece_id for word in ("hearth", "stove", "oven")):
            wings = [room for room in plan.rooms if room.uid.startswith(plan.uid + ":wing:")]
            if wings:
                bay = max(wings, key=lambda room: room.rect.w * room.rect.h)
                return piece.uid, bay.uid
    return None, None


def identify_workshop(plan, station_uid, bay_uid):
    """An oversized fixture can fall back to the main building."""
    if bay_uid:
        bay = next(r for r in plan.rooms if r.uid == bay_uid)
        if any(f.uid == station_uid and bay.rect.contains(f.x, f.y) for f in plan.furniture):
            bay.name = "Side workshop"
