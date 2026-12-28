"""Closed fortifications and road diversions for settlement plans v14+.

Survey before assigning lots. An invalid survey leaves the existing streets
intact, so a cramped site stays open rather than claiming a broken defense.
"""
from collections import deque
from dataclasses import replace

from worldseed.world.regional_plan import RoadSegmentPlan, stable_plan_uid

_CARDINAL = ((0, -1), (1, 0), (0, 1), (-1, 0))
_AROUND = _CARDINAL + ((1, 1), (1, -1), (-1, -1), (-1, 1))


def _neighbors(point, offsets=_CARDINAL):
    x, y = point
    for dx, dy in offsets:
        yield x + dx, y + dy


def _connected(start, cells):
    reached = {start}
    todo = [start]
    for p in todo:
        for q in _neighbors(p):
            if q in cells and q not in reached:
                reached.add(q)
                todo.append(q)
    return reached


def _envelope(design):
    cx, cy = design.center
    left, top, right, bottom = design.bounds
    a, b = design.extents
    west, east = max(cx-a, left+2), min(cx+a, right-2)
    north, south = max(cy-b, top+2), min(cy+b, bottom-2)
    profile = design.profile
    radius = min(a, b)
    cut = {"terraces": 2, "bastion": radius//6, "spine": radius//3,
           "crescent": radius//2}.get(profile, radius//4)
    cells = set()
    for x in range(west, east+1):
        for y in range(north, south+1):
            u, v = min(x-west, east-x), min(y-north, south-y)
            if u+v < cut:
                continue
            # Project the corners of a bastion, recess the long faces.
            if profile == "bastion" and min(u, v) < 3 and max(u, v) > cut+6:
                continue
            if profile == "terraces" and v < abs(x-cx)//12*2:
                continue
            if profile == "crescent" and y < cy and abs(x-cx)+v < radius//3:
                continue
            cells.add((x, y))
    return cells


def _outline(design, reserve):
    """Erode only from outdoors. Keep one dry bypass cell on both sides."""
    inside = _envelope(design)
    pending = [p for p in inside if any(q not in inside for q in _neighbors(p, _AROUND))]
    queued = set(pending)
    for p in pending:
        if (p in reserve or not design.planner._legal(*p)
                or any(q in reserve or not design.planner._legal(*q) for q in _neighbors(p, _AROUND))):
            inside.remove(p)
            for q in _neighbors(p, _AROUND):
                if q in inside and q not in queued:
                    pending.append(q)
                    queued.add(q)
    if design.center not in inside:
        return set(), set()
    # A river can split the envelope into entirely separate islands. Keep
    # the component containing the common and trim single-cell projections.
    inside = _connected(design.center, inside)
    core = {p for p in inside if all(q in inside for q in _neighbors(p, _AROUND))}
    if design.center not in core:
        return set(), set()
    core = _connected(design.center, core)
    wall = {q for p in core for q in _neighbors(p, _AROUND) if q not in core}
    if (not set(design.plan.common_cells) <= core or not wall
            or _connected(min(wall), wall) != wall):
        return set(), set()
    return core, wall


def _portals(design, core, wall, network):
    """One tower-flanked opening per approach. Lanes cross at right angles."""
    width = 3 if design.city else 2
    cx, cy = design.center
    towers, lanes = set(), {}
    crossings = wall & network
    for dx, dy in _CARDINAL:
        straight = {(x, y) for x, y in wall if (x-dx, y-dy) in core
                    and (x+dx, y+dy) not in wall and (x+dx, y+dy) not in core}
        candidates = []
        for x, y in straight:
            run = [(x-i*dy, y+i*dx) for i in range(-1, width+1)]
            if ((x-cx)*dx + (y-cy)*dy < 5 or not straight.issuperset(run[1:-1])
                    or any(p not in wall or p in towers or p in lanes for p in run)):
                continue
            spans = [[(u-dx, v-dy), (u, v), (u+dx, v+dy)] for u, v in run[1:-1]]
            hits = sum(sum(p in network for p in span) for span in spans)
            # A road may strike a jagged stretch of cliff. Shift its entire
            # crossing to the nearest straight dry run, never trim its width.
            distance = 0 if hits else min((abs(x-u)+abs(y-v) for u,v in crossings), default=99)
            if distance > 12:
                continue
            offset = abs((x-cx)*dy - (y-cy)*dx)
            candidates.append((distance, offset//8, -hits, offset, run, spans))
        if candidates:
            *_, run, spans = min(candidates)
            towers.update((run[0], run[-1]))
            for span in spans:
                lanes[span[1]] = span
    return towers, lanes


def _path(starts, goals, allowed, gates):
    """Shortest bypass confined to the reserved verge and straight gates."""
    todo = deque(sorted(starts))
    previous = dict.fromkeys(todo)
    while todo:
        p = todo.popleft()
        if p in goals:
            result = []
            while p is not None:
                result.append(p)
                p = previous[p]
            return result[::-1]
        for q in _neighbors(p):
            if q not in allowed or q in previous or p in gates and q in gates:
                continue
            previous[q] = p
            todo.append(q)
    return []


def _divert(road, wall, allowed, gates):
    result = []
    for p in road.polyline:
        if p in wall:
            continue
        if result and result[-1] != p and p not in _neighbors(result[-1]):
            path = _path([result[-1]], {p}, allowed, gates)
            if not path:
                return None
            result.extend(path[1:-1])
        if not result or result[-1] != p:
            result.append(p)
    return result


def survey(design, roads, network, reserved):
    """Commit one coherent wall and street network, returning road ID changes."""
    design.wall, design.gates, design.towers = set(), set(), set()
    if not design.fortified:
        return {}
    core, wall = _outline(design, reserved)
    towers, gates = _portals(design, core, wall, network)
    if not gates:
        return {}
    allowed = {q for p in wall for q in _neighbors(p, _AROUND) if q not in wall}
    if any(p in reserved or not design.planner._legal(*p) for p in allowed | wall):
        return {}
    allowed.update(gates)
    revised, changes = [], {}
    for road in roads:
        if wall.isdisjoint(road.polyline):
            revised.append(road)
            continue
        diverted = _divert(road, wall, allowed, gates)
        if diverted is None:
            return {}
        if len(diverted) < 2:
            # A short parallel street entirely swallowed by the curtain.
            if road.route_id or road.road_class == "service_path":
                return {}
            continue
        uid = stable_plan_uid("road", design.plan.uid, "gated:"+road.uid, diverted)
        changes[road.uid] = uid
        revised.append(replace(road, uid=uid, polyline=diverted))

    def add(path):
        uid = stable_plan_uid("road", design.plan.uid, "gate-approach", path)
        revised.append(RoadSegmentPlan(uid, settlement_plan_id=design.plan.uid,
            road_class="road", polyline=path, width=1,
            surface="cobble" if design.paved else "packed_earth"))

    for span in gates.values():
        add(span)
    cells = {p for road in revised for p in road.polyline}
    # Reconnect junctions which lay directly under the wall. Only allow
    # detours along its clear verge, never across fields or through towers.
    center = design.center if design.center in cells else min(cells)
    reached = _connected(center, cells)
    while reached != cells:
        path = _path(reached & allowed, cells - reached, allowed, gates)
        if not path:
            return {}
        add(path)
        cells.update(path)
        reached = _connected(center, cells)
    roads[:] = revised
    network.clear()
    network.update(cells)
    design.wall, design.gates, design.towers = wall, set(gates), towers
    design.inner_cells = core
    return changes
