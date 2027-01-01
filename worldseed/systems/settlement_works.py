"""Terrain-constrained public works owned by v13+ settlement plans."""
from __future__ import annotations

from worldseed.world.regional_plan import (
    LandUseParcel, StructurePiecePlan, StructurePlanState, stable_plan_uid,
)

PUBLIC_WORKS = frozenset({"town_wall", "street_lighting", "training_yard", "camp_yard", "dock"})
_CARDINAL = ((0,1),(1,0),(0,-1),(-1,0))


def curtain(design, roads, reserved):
    """Select a chamfered defensive perimeter around the inhabited core.

    Keep production sites outside the line where they touch it. Stop at
    natural barriers rather than bridging water with a palisade. Gates use
    actual roads, including route-bound approaches and agricultural lanes.
    """
    if not design.fortified:
        return set()
    left,top,right,bottom = design.bounds
    cx,cy = design.center
    best, selected = None, set()
    for offset in (0, 1, -1, 2):
        radius = design.radius + offset
        cut = radius // 4
        west,east = max(cx-radius,left+1), min(cx+radius,right-1)
        north,south = max(cy-radius,top+1), min(cy+radius,bottom-1)
        if min(east-west,south-north) < 19:
            continue
        # A single-cell outline with stair-step corners closes diagonal gaps.
        inside = {(x,y) for x in range(west,east+1) for y in range(north,south+1)
                  if min(x-west,east-x) + min(y-north,south-y) >= cut}
        # Recess the wall around a field or mine crossing the boundary. Only
        # carve from the outside in, so interior sites never get their own ring.
        notches = {p for p in reserved if p in inside
                   and any((p[0]+dx,p[1]+dy) not in inside for dx,dy in _CARDINAL)}
        todo = sorted(notches)
        for x,y in todo:
            for dx,dy in _CARDINAL:
                p = x+dx,y+dy
                if p in reserved and p in inside and p not in notches:
                    notches.add(p)
                    todo.append(p)
        # Leave one open strip between the outer wall and farm lanes.
        # Otherwise a lane parallel to the farm can become dozens of gates.
        if notches:
            for _ in range(2):
                notches.update({(x+i,y+j) for x,y in notches for i,j in _CARDINAL})
            inside -= notches
        for step in range(5):
            outline = {(x,y) for x,y in inside if any((x+i,y+j) not in inside
                       for i,j in ((1,1),(1,-1),(-1,1),(-1,-1)))}
            # Where a road runs along the boundary, pull the wall inward by
            # a cell until only one- or two-lane crossings need gatehouses.
            gates = outline & roads
            slide = {(x,y) for x,y in gates if (
                (x+1,y) in gates and (x-1,y) in gates
                or (x,y+1) in gates and (x,y-1) in gates)}
            if not slide or step == 4:
                break
            inside -= slide
        outline -= reserved
        if not outline or outline.intersection(design.plan.common_cells):
            continue
        legal = {p for p in outline if p in roads or design.planner._legal(*p)}
        legal = {(x,y) for x,y in legal if any((x+i,y+j) in legal for i,j in _CARDINAL)}
        gates = legal & roads
        if len(gates) < 2 or 5*len(legal) < 4*len(outline):
            continue
        # Favor short crossings, not streets running along the curtain.
        score = (len(outline)-len(legal))*4 + len(gates), abs(offset)
        if best is None or score < best:
            best, selected = score, legal
    return selected


def _coordinates(cells):
    return sorted(cells, key=lambda p:(p[1],p[0]))


def _public_site(plan, parcels, structures, pieces, function, cells, gate, access, props, parcel=None):
    ordered = _coordinates(cells)
    if parcel is None:
        parcel = LandUseParcel(stable_plan_uid("parcel",plan.uid,function,ordered), plan.uid,
            cells=ordered, kind="defense" if function=="town_wall" else "civic",
            purpose=function, access_road_id=access)
        parcels.append(parcel)
    uid = stable_plan_uid("structure",parcel.uid,function,ordered)
    ids = []
    for (x,y), piece_id, role in props:
        piece_uid = stable_plan_uid("piece",uid,piece_id,[(x,y)])
        ids.append(piece_uid)
        layer = "ground" if role=="floor" else "structure"
        pieces.append(StructurePiecePlan(piece_uid,uid,piece_id,x,y,layer,role))
    structures.append(StructurePlanState(uid,plan.uid,"core:generated_"+function,function,
        footprint=ordered, entrance=gate, piece_ids=ids, building_type="outdoor_worksite",
        building_form="open_worksite", construction_stage="complete"))
    parcel.structure_ids.append(uid)


def _drill_ground(plan, roads, parcels, structures, pieces, lot):
    """Keep both shooting lanes and the central drill aisle clear."""
    x0,x1 = min(x for x,y in lot.cells),max(x for x,y in lot.cells)
    y0,y1 = min(y for x,y in lot.cells),max(y for x,y in lot.cells)
    cx,cy = (x0+x1)//2,(y0+y1)//2
    street = next(r for r in roads if r.uid == lot.access_road_id)
    gate = min(street.polyline,key=lambda p:abs(p[0]-cx)+abs(p[1]-cy))
    dx = (gate[0]-cx)//(cx-x0+1)
    dy = (gate[1]-cy)//(cy-y0+1)
    props = [(cell,"core:packed_earth_plain_floor_piece","floor") for cell in lot.cells]
    back = cy-y0-1
    if plan.version >= 24:
        dx,dy = gate[0]-cx,gate[1]-cy
        if abs(dx)>abs(dy):
            dx,dy,back = (1 if dx>0 else -1),0,cx-x0-1
        else:
            dx,dy = 0,(1 if dy>0 else -1)
        # A central aisle separates melee practice from two clear shooting lanes.
        lanes = ((-2,-1,"training_dummy"), (-2,back,"training_dummy"),
                 (1,back,"archery_target"), (3,back,"archery_target"))
    else:
        lanes = tuple((side,depth,key) for side in (-2,2)
                      for depth,key in ((-1,"training_dummy"),(back,"archery_target")))
    for side,depth,key in lanes:
        pos = (cx+dy*side-dx*depth,cy-dx*side-dy*depth)
        props.append((pos, "core:"+key, "training_fixture"))
    _public_site(plan,parcels,structures,pieces,"training_yard",lot.cells,
                 gate,street.uid,props,lot)


def _lanterns(design, roads, by_cell, occupied):
    if not design.urban and (design.plan.rank != "village" or design.wealth < 60):
        return []
    lamps = []
    gap = 8 if design.city else 11 if design.paved else 15
    cx,cy = design.center
    for road in roads:
        if road.road_class in {"service_path","alley"}:
            continue
        for x,y in road.polyline:
            if max(abs(x-cx),abs(y-cy)) > design.radius-1:
                continue
            if any(max(abs(x-a),abs(y-b)) < gap for (a,b),_,_ in lamps):
                continue
            for dx,dy in _CARDINAL:
                p = x+dx,y+dy
                if (p not in occupied and p not in by_cell and design.planner._legal(*p)
                        and sum((p[0]+i,p[1]+j) in by_cell for i,j in _CARDINAL)==1):
                    lamps.append((p,(x,y),road.uid))
                    break
            if len(lamps) >= 80:
                return lamps
    return lamps


def build(design, roads, parcels, structures, pieces):
    """Add stable plan objects only after final frontage and service roads exist."""
    plan = design.plan
    by_cell = {cell: road.uid for road in roads for cell in road.polyline}
    for lot in parcels:
        if lot.purpose=="training_yard":
            _drill_ground(plan,roads,parcels,structures,pieces,lot)
    if design.wall:
        gates = design.wall.intersection(by_cell)
        towers = design.towers if plan.version >= 14 else set()
        if plan.version >= 14 and gates != design.gates:
            raise ValueError("Service path breached the surveyed town wall")
        tower = "core:town_tower_stone" if design.stone else "core:town_tower_wood"
        gate = min(gates, key=lambda p:(p[1],p[0]))
        fort = "core:town_rampart" if design.stone else "core:town_palisade"
        portal = "core:town_gate_stone" if design.stone else "core:town_gate_wood"
        props = [(p,portal,"town_gate") if p in gates else (p,tower if p in towers else fort,"town_wall")
                 for p in _coordinates(design.wall)]
        _public_site(plan,parcels,structures,pieces,"town_wall",
                     design.wall,gate,by_cell[gate],props)
    occupied = {p for lot in parcels for p in lot.cells} | {(p.x,p.y) for p in pieces}
    lamps = _lanterns(design,roads,by_cell,occupied)
    if lamps:
        props = [(p,"core:street_lantern","street_light") for p,_,_ in lamps]
        _public_site(plan,parcels,structures,pieces,"street_lighting",
                     {p for p,_,_ in lamps}, lamps[0][1], lamps[0][2],props)
