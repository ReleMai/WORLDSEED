"""Survey small, street-facing merchant leases after final road trimming."""
from worldseed.world.regional_plan import (
    LandUseParcel, StructurePiecePlan, StructurePlanState, stable_plan_uid,
)


def place_stalls(districts, roads, parcels, structures, pieces):
    plan = districts.plan
    limit = {"hamlet": 2, "village": 4, "town": 7, "city": 12}.get(plan.rank, 0)
    if plan.version >= 21:
        limit += {"hamlet": 2, "village": 3, "town": 5, "city": 9}.get(plan.rank, 0)
    if not limit or not roads:
        return
    street = {cell: road.uid for road in roads for cell in road.polyline}
    busy = set(street) | {cell for parcel in parcels for cell in parcel.cells}
    busy.update((p.x, p.y) for p in pieces)
    if plan.version >= 26:
        # Replacement pitches found after street trimming need the same
        # one-cell separation from walls as the surveyed market rows.
        busy.update((x+dx,y+dy) for s in structures if s.enclosed for x,y in s.footprint
                    for dx,dy in ((0,1),(0,-1),(1,0),(-1,0)))
    anchors = [s.entrance for s in structures if s.function == "market" and s.entrance]
    anchors = anchors or [districts.center]
    left, top, right, bottom = districts.bounds
    def distance(gate):
        return min(abs(gate[0]-x) + abs(gate[1]-y) for x, y in anchors)

    # The gate is the existing road cell. The booth and its storage stay
    # wholly inside the lease. Never move the road or cut a hole in a wall.
    used = []
    leases = dict(getattr(districts, "booths", ()))
    gates = sorted(street, key=lambda p: (distance(p), p[1], p[0]))
    if plan.version >= 23:
        # Revalidate surveyed rows after frontage paths and wall trim. Prefer
        # those pitches even when a service alley lies closer to the hall.
        gates = [p for p in leases if p in street] + [p for p in gates
                 if p not in leases and distance(p) <= 20]
    for gate in gates:
        if len(used) == limit or (gate not in leases and distance(gate) > 32):
            break
        x, y = gate
        if gate in districts.wall or any(abs(x-u) + abs(y-v) < 4 for u, v in used):
            continue
        for dx, dy in ((0,-1), (1,0), (-1,0), (0,1)):
            cells = [(x+dx*d-dy*w, y+dy*d+dx*w) for d in (1,2) for w in (-1,0,1)]
            if gate in leases and leases[gate] != cells:
                continue
            if plan.version >= 23 and gate not in leases:
                if not all((x-dy*i, y+dx*i) in street for i in (-1,1)):
                    continue
            if not busy.isdisjoint(cells) or not all(
                left <= a <= right and top <= b <= bottom and districts.planner._legal(a,b)
                for a, b in cells
            ):
                continue
            lot = stable_plan_uid("parcel", plan.uid, "street-stall", cells)
            uid = stable_plan_uid("structure", lot, "market", cells)
            counter = cells[4]
            fixture = stable_plan_uid("piece", uid, "counter", [counter])
            parcels.append(LandUseParcel(lot, plan.uid, kind="civic", purpose="street_stall",
                access_road_id=street[gate], cells=cells, structure_ids=[uid]))
            structures.append(StructurePlanState(uid, plan.uid, "core:generated_market", "market",
                footprint=list(cells), entrance=gate, building_form="street_stall", workplace_role="merchant",
                building_type="outdoor_worksite", construction_stage="complete",
                piece_ids=[fixture]))
            pieces.append(StructurePiecePlan(fixture, uid, "core:market_stall_piece",
                                             *counter, "structure", "fixture"))
            busy.update(cells)
            used.append(gate)
            break
