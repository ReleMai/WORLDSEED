"""Civic frontage and the pinned v16 camp layout."""
from collections import deque

from worldseed.world.regional_plan import RoadSegmentPlan, stable_plan_uid

OFFICES = {
    "prison": "warden", "armory": "quartermaster", "treasury": "treasurer",
    "mayoral_manor": "mayor", "command_post": "general", "scout_lodge": "scout",
    "guardhouse": "guard", "meeting_hall": "",
}
CAMP = {"captain_pavilion": "chieftain", "raider_tent": "raider",
        "stockade": "gaoler", "loot_tent": "fence"}
SITES = {**OFFICES, **CAMP}


def extend(planner, plan, roads, parcels, structures, rooms, pieces, bounds):
    """Try compact frontage first. Never cut a wall, building or other lot."""
    streets = planner._road_cell_set(roads)
    if not streets or not getattr(planner.world, "registry", None):
        return
    blocked = {cell for lot in parcels for cell in lot.cells}
    blocked.update((p.x,p.y) for p in pieces)
    blocked.update(p for s in structures for p in s.footprint)
    cx,cy = plan.common_cells[len(plan.common_cells)//2]
    left,top,right,bottom = bounds
    radius = lambda p: max(abs(p[0]-cx),abs(p[1]-cy))
    # Multi-source search over free service corridors. Parent pointers keep
    # every new lane contiguous with a real street. Only search at preparation.
    camp = []
    def add(group, far):
        starts = sorted(streets - blocked, key=lambda p: ((-1 if far else 1)*radius(p),p))
        if not starts:
            return
        if far:
            starts = [p for p in starts if left+12<p[0]<right-12 and top+14<p[1]<bottom-9][:36] or starts[:24]
        else:
            starts = [p for p in starts if not camp or max(abs(p[0]-camp[0]),abs(p[1]-camp[1]))>28]
        queue = deque(starts)
        parent = dict.fromkeys(starts)
        anchor = None
        todo = list(group)
        limit_per_lot = 6500 if planner.version>=17 and plan.rank=="city" else 3200
        budget = limit_per_lot
        while todo and queue and budget:
            pos = queue.popleft()
            budget -= 1
            x,y = pos
            if not (left<=x<=right and top<=y<=bottom):
                continue
            if pos in blocked:
                continue
            for p in ((x,y-1),(x+1,y),(x-1,y),(x,y+1)):
                if p not in parent and p not in blocked and planner._legal(*p):
                    parent[p] = pos
                    queue.append(p)
            if not far and camp and max(abs(x-camp[0]),abs(y-camp[1]))<28:
                continue
            if far and (radius(pos)<32 or anchor and max(abs(x-anchor[0]),abs(y-anchor[1]))>21):
                continue
            if x-3<left or x+3>right or y-7<top:
                continue
            footprint = planner._rect((x,y-4),7,7)
            if footprint & blocked or footprint & streets:
                continue
            path = [pos]
            while path[-1] not in streets and parent[path[-1]] is not None:
                path.append(parent[path[-1]])
            if path[-1] not in streets or set(path) & (blocked | footprint):
                continue
            name = todo[0]
            slot = "frontier:"+name
            lot = planner._parcel(plan.uid,slot,"civic",name,(x,y-4),7,7,
                                  forbidden=blocked,road_cells=streets,min_legal_ratio=100)
            if not lot:
                continue
            lane = []
            if len(path)>1:
                uid = stable_plan_uid("road",plan.uid,slot,path)
                lane = [RoadSegmentPlan(uid=uid, settlement_plan_id=plan.uid, road_class="path",
                                        polyline=path[::-1], width=1, surface="earth")]
                lot.access_road_id = uid
            else:
                lot.access_road_id = next(r.uid for r in roads if pos in r.polyline)
            planner._access_reserved = blocked
            options = roads+lane
            result = planner._plan_building(lot,options,slot=slot,function=name,
                                             archetype=plan.archetype,large=False)
            if not result:
                continue
            building, inside, props = result
            building.workplace_role = group[name]
            lot.structure_ids.append(building.uid)
            parcels.append(lot)
            structures.append(building)
            pieces.extend(props)
            rooms.extend(inside)
            roads.extend(options[len(roads):])
            streets.update(planner._road_cell_set(options))
            blocked.update(footprint)
            blocked.update((p.x,p.y) for p in props)
            if not anchor:
                anchor = pos
                if far: camp.extend(pos)
            todo.pop(0)
            budget = limit_per_lot
            # The lane and building just changed the reachable frontier.
            # Restart from nearby open pavement so no parent crosses a new lot.
            pool = streets - blocked
            if far:
                order = lambda p: (abs(p[0]-anchor[0])+abs(p[1]-anchor[1]),p)
            else:
                order = lambda p: (radius(p),p)
            # A large, built-out city may have more than 500 occupied
            # street frontages. Include reachable outer civic lots in v17.
            limit = 24 if far else 1400 if planner.version>=17 else 500
            queue = deque(sorted(pool,key=order)[:limit])
            parent = dict.fromkeys(queue)
    try:
        if planner.version==16:
            add(CAMP,True)
        add(OFFICES,False)
        if planner.version>=17:
            from . import frontier_camp
            frontier_camp.bounty_board(structures,parcels,pieces,streets)
            frontier_camp.extend(planner,plan,roads,parcels,structures,rooms,pieces)
    finally:
        planner._access_reserved = set()
