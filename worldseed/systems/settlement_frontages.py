"""Extra exterior doors and attached service courts for v15 buildings."""
from collections import deque


_CARDINAL = ((0,-1), (-1,0), (1,0), (0,1))
_PUBLIC = {"market", "inn", "barracks", "watchhouse", "clinic", "school", "archive",
           "outskirt_camp", "brewery", "bakery", "tannery", "weavery", "butcher", "pottery",
           "mason_yard"}


def _link(planner, start, network, blocked):
    """Find the first street within one block, respecting other parcels."""
    if start in network:
        return [start]
    if start in blocked or not planner._legal(*start):
        return []
    previous = {start: None}
    todo = deque([(start, 0)])
    while todo and len(previous) <= 512:
        (x, y), depth = todo.popleft()
        if depth >= 18:
            continue
        for dx, dy in _CARDINAL:
            p = (x+dx, y+dy)
            if p in previous or p in blocked:
                continue
            if p in network:
                path = [p, (x,y)]
                while previous[path[-1]] is not None:
                    path.append(previous[path[-1]])
                return path[::-1]
            if planner._legal(*p):
                previous[p] = (x,y)
                todo.append((p, depth+1))
    return []


def _yard(planner, footprint, parcel, door, network, blocked):
    """Return two arms abutting the rear wall and a gate facing the exit."""
    x, y = door
    left = min(a for a,b in footprint if b == y)
    right = max(a for a,b in footprint if b == y)
    if not left < x < right:
        return None
    for depth in (3, 2):
        court = {(u,y-d) for u in range(left,right+1) for d in range(1,depth+1)}
        if (not court <= parcel or court & (network | footprint)
                or any(not planner._legal(*p) for p in sorted(court))):
            continue
        gate = x,y-depth
        path = _link(planner, (x,y-depth-1), network, blocked | court)
        if not path:
            continue
        fence = {(u,y-depth) for u in range(left,right+1)}
        fence.update((u,y-d) for u in (left,right) for d in range(1,depth))
        return [gate, *sorted(fence-{gate})], [(x,y-d) for d in range(1,depth+1)] + path
    return None


def work_court(planner, footprint, parcel, primary_path, roads):
    """Connect a rear yard to the street independently of access to the shop."""
    network = roads | set(primary_path)
    blocked = footprint | (planner._access_reserved - parcel - network)
    rear = min(y for _, y in footprint)
    row = sorted(x for x, y in footprint if y == rear)
    centre = (row[0] + row[-1]) // 2
    for x in sorted(row[1:-1], key=lambda x: abs(x - centre)):
        court = _yard(planner, footprint, parcel, (x, rear), network, blocked)
        if court:
            return court
    return [], []


def additional_entrance(planner, function, parcel, footprint, shell, interior,
                        primary, primary_path, roads, fenced):
    """Only place an opening with clear landings and a route to a real street."""
    if not fenced and function not in _PUBLIC:
        return None
    network = roads | set(primary_path)
    blocked = footprint | (planner._access_reserved - parcel - network)
    cx = (min(x for x,y in footprint) + max(x for x,y in footprint)) // 2
    cy = (min(y for x,y in footprint) + max(y for x,y in footprint)) // 2
    candidates = []
    for x,y in shell:
        if abs(primary[0]-x)+abs(primary[1]-y) < 3:
            continue
        exits = [(dx,dy) for dx,dy in _CARDINAL if (x+dx,y+dy) not in footprint]
        if len(exits) != 1:
            continue
        dx,dy = exits[0]
        outside, inside = (x+dx,y+dy), (x-dx,y-dy)
        if (inside not in interior or outside in blocked or not planner._legal(*outside)
                or dy == 1 or (x-2*dx,y-2*dy) not in interior):
            continue
        candidates.append((dy != -1, abs(x-cx)+abs(y-cy), (x,y), inside, outside))
    best = None
    for side, offset, door, inside, outside in sorted(candidates):
        if fenced and not side:
            courtyard = _yard(planner, footprint, parcel, door, network, blocked)
            if courtyard:
                rails, path = courtyard
                return door, inside, path, rails
        path = _link(planner, outside, network, blocked)
        if path and len(path) <= 10:
            row = (len(path)+offset+2*side, door, inside, path)
            if best is None or row < best:
                best = row
    if best is not None:
        _, door, inside, path = best
        return door, inside, path, []
    return None
