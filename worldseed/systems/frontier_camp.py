"""V17 outlaw lots, connected to a surveyed roadside ambush point by one trail."""
from __future__ import annotations

from heapq import heappop, heappush

from worldseed.core.rng import hash_u64
from worldseed.world.regional_plan import RoadSegmentPlan, StructurePiecePlan, stable_plan_uid
from .frontier_sites import CAMP
from .settlement_works import _public_site

# Positions relative to the clearing, with a free aisle down the middle.
LOTS = {"captain_pavilion":(-6,-6), "raider_tent":(6,-6),
        "stockade":(-6,4), "loot_tent":(6,4)}
CARDINAL = ((0,-1),(1,0),(0,1),(-1,0))
GATE = (0,11)
TENTS = ((-2,-8),(2,-8),(-2,-5),(2,-5),(-10,3),(10,3))


def muster(sim,actor,town,fires,occupied):
    """Start a newcomer at a free tile by their actual fire or canvas door."""
    plan = sim.settlement_physicalization
    bunk = actor.backstory.get("bunk")
    tents = plan.camp_tents.get(town,())
    if bunk and 2<=int(bunk)<len(tents):
        anchor = tents[int(bunk)]
    elif fires and actor.occupation in ("outrider","lookout"):
        anchor = fires[0 if actor.occupation=="outrider" else -1]
    else:
        return False
    for dx,dy in ((0,1),(1,0),(-1,0),(0,-1)):
        pos = anchor.moved(dx,dy)
        cell = plan.cell_at(pos)
        if (not cell or cell.fixture_piece_id or cell.structure_piece_id or cell.road_ids
                or (pos.x,pos.y) in occupied or not plan.passable(pos)
                or sim.npcs.nearby_npcs(pos,0)):
            continue
        if sim.world.prepared_tile_at(pos) and not sim._prepared_shell_landing(pos):
            continue
        actor.x,actor.y = pos.x,pos.y
        occupied.add((pos.x,pos.y))
        return True
    return False


def bounty_board(structures,parcels,pieces,streets):
    """Use a free curb in the prison's own parcel, beside its door approach."""
    prison = next((s for s in structures if s.function=="prison"),None)
    if not prison:
        return
    yard = next(lot for lot in parcels if prison.uid in lot.structure_ids)
    occupied = streets | {(p.x,p.y) for p in pieces}
    x,y = prison.entrance
    choices = [(abs(a-x)+abs(b-y-1),b,a) for a,b in yard.cells
               if (a,b) not in occupied and any((a+i,b+j) in streets for i,j in CARDINAL)]
    if not choices:
        return
    _,y,x = min(choices)
    uid = stable_plan_uid("piece",prison.uid,"bounty_board",[(x,y)])
    pieces.append(StructurePiecePlan(uid,prison.uid,"core:bounty_board",x,y,role="bounty_board"))
    prison.piece_ids.append(uid)


def _ring(x,y):
    """Two-step recessed corners keep cardinal neighbors joined, even at bends."""
    corners = ((-9,-11),(9,-11),(9,-10),(12,-10),(12,8),(10,8),
               (10,11),(-10,11),(-10,8),(-12,8),(-12,-10),(-9,-10))
    for (a,b),(c,d) in zip(corners,corners[1:]+corners[:1]):
        dx,dy = (c>a)-(c<a),(d>b)-(d<b)
        while (a,b)!=(c,d):
            yield x+a,y+b
            a,b = a+dx,b+dy


def _trail(planner,start,road,blocked,bounds):
    """A bounded, cardinal hillside spur. No crossing another lot or water."""
    left,top,right,bottom = bounds
    if start in blocked or not planner._legal(*start):
        return []
    todo = [(0,0,start)]
    previous = {start:None}
    costs = {start:0}
    while todo and len(costs)<640:
        _,cost,point = heappop(todo)
        if point==road:
            result = [point]
            while previous[result[-1]]:
                result.append(previous[result[-1]])
            return result
        if cost!=costs[point]:
            continue
        for dx,dy in CARDINAL:
            x,y = neighbor = point[0]+dx,point[1]+dy
            if not (left<=x<=right and top<=y<=bottom):
                continue
            if (neighbor!=road and neighbor in blocked) or not planner._legal(x,y):
                continue
            env = planner._env(x,y)
            added = cost+10+env.slope//12+env.flood_risk//10
            if added>=costs.get(neighbor,10**6):
                continue
            previous[neighbor] = point
            costs[neighbor] = added
            remaining = abs(road[0]-x)+abs(road[1]-y)
            heappush(todo,(added+12*remaining,added,neighbor))
    return []


def _locations(planner,plan,roads,occupied,streets):
    """Prioritize trade gateways. Keep the yard on a separate piece of land."""
    cx,cy = plan.common_cells[len(plan.common_cells)//2]
    left,top = (cx//512)*512+8,(cy//512)*512+8
    bounds = left,top,left+495,top+495
    setback = {"homestead":72,"hamlet":78,"village":84,"town":102,"city":128}[plan.rank]
    def radius(p):
        return max(abs(p[0]-cx),abs(p[1]-cy))
    taps = []
    forbidden = occupied | streets
    for road in roads:
        if not road.polyline or road.blocked:
            continue
        priority = 0 if road.route_id else 1 if road.polyline[-1] in plan.gateway_cells else 2
        for point in road.polyline:
            if (point not in occupied and radius(point)>=14
                    and any((point[0]+i,point[1]+j) not in forbidden for i,j in CARDINAL)):
                taps.append((priority,-radius(point),point))
    seen = set()
    tested = 0
    for priority,_,tap in sorted(taps):
        if any(max(abs(tap[0]-x),abs(tap[1]-y))<7 for x,y in seen):
            continue
        seen.add(tap)
        if len(seen)>32:
            break
        # Work laterally off the road. Short unbound gateway streets need
        # a longer trail to keep the compound away from the town outskirts.
        dx,dy = tap[0]-cx,tap[1]-cy
        axis = (1 if dx>0 else -1,0) if abs(dx)>=abs(dy) else (0,1 if dy>0 else -1)
        side = -axis[1],axis[0]
        candidates = []
        for offset in (-26,26,-38,38,0):
            for r in (max(setback,radius(tap)),max(setback+12,radius(tap)+22)):
                x,y = (tap[0]+axis[0]*(r-radius(tap))+side[0]*offset,
                       tap[1]+axis[1]*(r-radius(tap))+side[1]*offset)
                if not (left+13<=x<=left+482 and top+12<=y<=top+483):
                    continue
                length = abs(x-tap[0])+abs(y+12-tap[1])
                if length>108 or length<10:
                    continue
                # Keep a strip of wilderness on every side. Test cheap
                # geometry before querying any more physical terrain.
                if not planner._rect((x,y),41,39).isdisjoint(forbidden):
                    continue
                env = planner._env(x,y)
                if env and not env.open_water:
                    score = length+env.slope+env.flood_risk-getattr(env.resources,"timber",0)//5
                    candidates.append((score,y,x))
        # In an unbound survey a gateway may end inside a farm. Keep a
        # trial for several different streets before spending all the
        # pathfinding work on variations of a single landlocked approach.
        for _,y,x in sorted(candidates)[:3 if priority==0 else 1]:
            tested += 1
            if tested>24:
                return
            field = planner._rect((x,y),25,23)
            if not all(planner._legal(*cell) for cell in sorted(field)):
                continue
            path = _trail(planner,(x,y+12),tap,forbidden|field,bounds)
            if path:
                yield x,y,field,path+[(x,y+11)]


def _yard(planner,plan,x,y,cells,lanes):
    wall = set(_ring(x,y))
    gate = x+GATE[0],y+GATE[1]
    props = [(gate,"core:camp_gate","camp_gate")]
    for a,b in sorted(wall-{gate}):
        shape = "".join(tag for tag,(i,j) in zip("nsew",((0,-1),(0,1),(1,0),(-1,0)))
                        if (a+i,b+j) in wall)
        props.append(((a,b),"core:camp_wall_"+shape,"camp_wall"))
    for name,spots in (("sleep_tent",TENTS),("bonfire",((-2,1),(2,6))),
                       ("cage",((-9,0),(-7,0)))):
        props.extend(((x+a,y+b),"core:camp_"+name,"camp_fixture") for a,b in spots)
    empty = cells - lanes - {point for point,_,_ in props}
    scraps = sorted(empty,key=lambda p:(hash_u64(planner.seed,"camp-scraps",plan.uid,*p),p))[:18]
    props.extend((p,"core:camp_trash","camp_fixture") for p in scraps)
    return props


def extend(planner,plan,roads,parcels,structures,rooms,pieces):
    """Commit only a complete compound with real doors and one legal approach."""
    streets = planner._road_cell_set(roads)
    occupied = {cell for lot in parcels for cell in lot.cells} | {(p.x,p.y) for p in pieces}
    for x,y,field,path in _locations(planner,plan,roads,occupied,streets):
        lanes,lots,huts,inside,props = [],[],[],[],[]

        def add(name,points,trail=False):
            uid = stable_plan_uid("road",plan.uid,"camp:"+name,points)
            lanes.append(RoadSegmentPlan(uid,settlement_plan_id=plan.uid,polyline=points,
                road_class="trail" if trail else "path",surface="ambush_trail" if trail else "earth"))
            return uid

        spur = add("ambush",path,True)
        add("aisle",[(x,y+i) for i in range(-2,12)])
        streets_by_row = {k:add(str(k),[(x+i,y+k) for i in range(-8,9)]) for k in (-2,8)}
        pavement = planner._road_cell_set(lanes)
        planner._access_reserved = set(_ring(x,y))
        for name,(dx,dy) in LOTS.items():
            slot = "frontier:"+name
            lot = planner._parcel(plan.uid,slot,"civic",name,(x+dx,y+dy),7,7,
                forbidden=occupied,road_cells=pavement,access_road_id=streets_by_row[dy+4],
                min_legal_ratio=100)
            built = lot and planner._plan_building(lot,lanes,slot=slot,function=name,
                                                    archetype=plan.archetype,large=False)
            if not built:
                break
            hut,floor,furniture = built
            hut.workplace_role = CAMP[name]
            lot.structure_ids.append(hut.uid)
            lots.append(lot)
            huts.append(hut)
            inside.extend(floor)
            props.extend(furniture)
        if len(huts)!=len(CAMP):
            continue
        yard = field-{cell for lot in lots for cell in lot.cells}
        fixtures = _yard(planner,plan,x,y,yard,planner._road_cell_set(lanes))
        _public_site(plan,lots,huts,props,"camp_yard",yard,path[-1],spur,fixtures)
        roads.extend(lanes)
        parcels.extend(lots)
        structures.extend(huts)
        rooms.extend(inside)
        pieces.extend(props)
        return
