"""Finish the surveyed street network after lots and entrances are known."""
from collections import deque
from dataclasses import replace

from worldseed.world.regional_plan import stable_plan_uid


def _neighbors(p):
    x, y = p
    return (x-1,y), (x+1,y), (x,y-1), (x,y+1)


def _nearest(cells, target):
    x, y = target
    return min(cells, key=lambda p: (abs(p[0]-x)+abs(p[1]-y), p))


def _trim(cells, stops):
    """Peel unused ends, including paired lanes. Never disconnect a junction."""
    todo = deque(sorted(cells - stops))
    while todo:
        p = todo.popleft()
        if p not in cells or p in stops:
            continue
        adjacent = [q for q in _neighbors(p) if q in cells]
        remove = {p}
        if len(adjacent) == 2:
            # A two-wide spur has no degree-one endpoint. Both outside
            # corners can go if the remaining two cells still touch.
            for q, r in (adjacent, adjacent[::-1]):
                if q in stops:
                    continue
                opposite = (q[0]+r[0]-p[0], q[1]+r[1]-p[1])
                if opposite in cells and set(_neighbors(q)).intersection(cells) == {p, opposite}:
                    remove.add(q)
                    break
            if len(remove) == 1:
                continue
        elif len(adjacent) > 2:
            continue
        cells.difference_update(remove)
        for point in sorted(remove):
            todo.extend(q for q in _neighbors(point) if q in cells and q not in stops)


def _runs(path, keep):
    """Split trimmed bends into independent cardinal segments."""
    run = []
    for point in path:
        if point in keep:
            run.append(point)
        elif run:
            yield run
            run = []
    if run:
        yield run


def finish(design, roads, parcels, structures, pieces):
    """Preserve supply paths, actual doors, regional links and defense lanes."""
    plan = design.plan
    network = {p for road in roads for p in road.polyline}
    if not network:
        return
    stops = {design.center}
    for gate, _ in getattr(design, 'booths', ()):
        stops.add(gate)
        stops.update(p for p in _neighbors(gate) if p in network)
    approaches = set()
    for gate in design.gates:
        stops.add(gate)
        for p in _neighbors(gate):
            if p in network and p not in design.wall:
                stops.add(p)
                if p not in design.inner_cells:
                    approaches.add(p)
    for piece in pieces:
        point = piece.x, piece.y
        if piece.role == "entrance":
            stops.update(set(_neighbors(point)) & network)
        elif piece.role in {"yard_gate", "field_gate", "pen_gate"}:
            stops.add(point)
    stops.update(st.entrance for st in structures if st.entrance and not st.enclosed)
    original = {r.uid: r for r in roads}
    for parcel in parcels:
        if parcel.purpose in {"training_yard", "field"} and parcel.access_road_id in original:
            line = original[parcel.access_road_id].polyline
            if parcel.purpose == "field":
                stops.update(line)
            else:
                stops.add(_nearest(line, parcel.cells[len(parcel.cells)//2]))
    for r in roads:
        if r.route_id:
            stops.update(r.polyline)
    _trim(network, stops)
    if len(network) < 2:
        return

    # Potential exits on an unbound regional plan belong at real approaches.
    # Bound routes retain their exact endpoint and crossing identity.
    bound = {r.polyline[-1] for r in roads if r.route_id}
    plan.gateway_cells = list(dict.fromkeys(
        p if p in bound else _nearest(approaches or network, p)
        for p in plan.gateway_cells))
    result, replacements = [], {}
    for road in roads:
        for run in _runs(road.polyline, network):
            if len(run) < 2:
                continue
            uid = road.uid
            if len(run) < len(road.polyline):
                uid = stable_plan_uid("road", plan.uid, "frontage:"+road.uid, run)
            result.append(replace(road, uid=uid, polyline=run))
            replacements.setdefault(road.uid, []).append(result[-1])
    # A junction can consist of the surviving cell of two clipped segments.
    # Keep its cardinal contact explicit for route-following consumers.
    missing = network - {p for r in result for p in r.polyline}
    for p in sorted(missing):
        neighbor = next(q for q in _neighbors(p) if q in network)
        line = [p, neighbor]
        uid = stable_plan_uid("road", plan.uid, "junction", line)
        result.append(RoadSegmentPlan(uid, settlement_plan_id=plan.uid, polyline=line,
            road_class="road", surface="cobble" if design.paved else "packed_earth"))
    for parcel in parcels:
        if not parcel.access_road_id:
            continue
        options = replacements.get(parcel.access_road_id) or result
        x, y = parcel.cells[len(parcel.cells)//2]
        parcel.access_road_id = min(options, key=lambda r: (
            min(abs(u-x)+abs(v-y) for u,v in r.polyline), r.uid)).uid
    roads[:] = result
