"""Bounded, exact clearance proof for a newly furnished floor.

Every solid is an axis-aligned rectangle. After expanding by an actor radius,
connect the open strips at obstacle edges. One flood from the entry proves all
required approaches without running a corner path search for each cupboard.
"""
from bisect import bisect_right

from worldseed.systems.interior_state import ACTOR_RADIUS


def approaches_clear(plan, occupants=()):
    obstacles = [*plan.walls, *(f.rect for f in plan.furniture if f.solid)]
    if len(obstacles) > 128:
        return False
    radius = ACTOR_RADIUS
    bounds = [(r.x-radius, r.y-radius, r.x+r.w+radius, r.y+r.h+radius) for r in obstacles]
    xs = sorted({radius, plan.width-radius, *(x for a, _, b, _ in bounds for x in (a, b))})
    ys = sorted({radius, plan.height-radius, *(y for _, a, _, b in bounds for y in (a, b))})
    ix = {x: i for i, x in enumerate(xs)}
    iy = {y: i for i, y in enumerate(ys)}
    # Pad each side by one blocked cell so a frontier cannot wrap rows.
    stride = len(xs)+1
    cells = bytearray(stride * (len(ys)+1))
    left, right = ix[radius]+1, ix[plan.width-radius]+1
    for y in range(iy[radius]+1, iy[plan.height-radius]+1):
        cells[y*stride+left:y*stride+right] = b"\1" * (right-left)
    for a, b, c, d in bounds:
        start, stop = ix[a]+1, ix[c]+1
        for y in range(iy[b]+1, iy[d]+1):
            cells[y*stride+start:y*stride+stop] = bytes(stop-start)

    def index(x, y):
        return bisect_right(ys, y) * stride + bisect_right(xs, x)

    origin = index(plan.entry_x, plan.entry_y)
    if not cells[origin]:
        return False
    frontier = [origin]
    cells[origin] = 2
    while frontier:
        i = frontier.pop()
        for n in (i-1, i+1, i-stride, i+stride):
            if cells[n] == 1:
                cells[n] = 2
                frontier.append(n)

    def reachable(x, y):
        return cells[index(x, y)] == 2

    if not all(reachable(a.x, a.y) for a in occupants):
        return False
    if not all(reachable(r.rect.x+r.rect.w//2, r.rect.y+r.rect.h//2) for r in plan.rooms):
        return False
    if not all(reachable(s.x+s.w//2, s.y+s.h-300) for s in plan.stairs):
        return False
    gap = radius + 70
    return all(reachable(f.x+f.w//2, f.y+f.h+gap) or reachable(f.x+f.w+gap, f.y+f.h//2)
               or reachable(f.x+f.w//2, f.y-gap) or reachable(f.x-gap, f.y+f.h//2)
               for f in plan.furniture if f.solid)
