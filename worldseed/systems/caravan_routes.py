"""Project strategic travel onto roads that the local plan already contains."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from worldseed.core.coords import WorldPos
from .route_planner import REGION_SIZE
from .state import pos_key

# Time at the loading apron on each end is included in the arrival estimate.
STOP_MINUTES = 90
PARLEY_MINUTES = 10


def halt(row,minute,duration=PARLEY_MINUTES):
    """Prepay a roadside stop once. Extending a stop charges only new minutes."""
    if minute<row.depart_minute+STOP_MINUTES or minute>=row.arrive_minute-STOP_MINUTES:
        return
    end = minute+duration
    delay = end-max(row.halt_until,minute)
    if delay>0:
        row.held_minutes += delay
        row.arrive_minute += delay
        row.halt_until = end


def travel_elapsed(row,minute):
    # Until the scheduled departure the prepaid portion of the current halt
    # must not move the convoy backwards along its trace.
    return max(minute,getattr(row,"halt_until",0))-row.depart_minute-row.held_minutes


@dataclass(frozen=True, slots=True)
class RoadTrace:
    region: str
    cells: tuple[tuple[int,int], ...]


def _approach(physical, skeleton, gateway, market):
    """Find the connected street closest to the market during preparation."""
    roads = {tuple(point) for road in skeleton.roads
             if not road.blocked and getattr(road,"surface","")!="ambush_trail"
             for point in road.polyline}
    if gateway not in roads:
        return ()
    pending = deque([gateway])
    parent = {gateway:None}
    best = gateway

    def distance(point):
        return abs(point[0]-market.x)+abs(point[1]-market.y)

    while pending:
        point = pending.popleft()
        if distance(point) < distance(best):
            best = point
            if distance(best) <= 1:
                break
        x,y = point
        for nxt in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
            if nxt not in roads or nxt in parent:
                continue
            pos = WorldPos(*nxt,0)
            if not physical.passable(pos):
                continue
            parent[nxt] = point
            pending.append(nxt)
    line = []
    while best != gateway:
        line.append(best)
        best = parent[best]
    return tuple(line)


def bind_roads(physical):
    """Rebuild only after the regional route and local streets are indexed."""
    bound = {}
    for road in physical.route_segments():
        cells = tuple(map(tuple,road.polyline))
        if len(cells) < 2:
            continue
        x,y = cells[0]
        for uid, market in physical.market_points.items():
            skeleton = physical.skeleton_for(uid)
            gates = {tuple(p) for p in skeleton.plan.gateway_cells}
            gates.update(tuple(link.polyline[-1]) for link in skeleton.roads
                         if link.route_id==road.route_id and link.polyline)
            if cells[0] in gates:
                cells = _approach(physical,skeleton,cells[0],market) + cells
            elif cells[-1] in gates:
                cells += _approach(physical,skeleton,cells[-1],market)[::-1]
        bound[road.route_id] = RoadTrace(f'{x//REGION_SIZE},{y//REGION_SIZE}',cells)
    return bound


def closed(state, route):
    road = state.route_infrastructure.get(route.physical_route_id)
    return route.capacity <= 0 or bool(road and road.blocked)


def _location(row, route, trace, minute, blocked):
    # Directed market edges share the canonical regional road. The reverse
    # edge walks exactly the same cells in reverse order, with no new path.
    if not route.waypoints:
        return None
    elapsed = travel_elapsed(row,row.checked_minute if blocked else minute)
    duration = max(1,row.arrive_minute-row.depart_minute-row.held_minutes-2*STOP_MINUTES)
    regions = len(route.waypoints)
    progress = min(duration,max(0,elapsed-STOP_MINUTES))*regions
    leg = min(regions-1,progress//duration)
    if route.waypoints[leg] != trace.region:
        return None
    # A full train queues on the street behind the leader while loading.
    n = len(trace.cells)
    start = min(n-1,row.wagons*3+row.guards+row.porters) if leg==0 else 0
    offset,remainder = divmod((n-1-start)*(progress-leg*duration),duration)
    offset += start
    rate = (n-1-start)*regions
    # Exactly how many discrete clock boundaries until the next change in
    # the projected cell? This also handles alternating long and short steps.
    wait = (duration-remainder+rate-1)//rate if rate else 1
    return (n-1-offset,-1,wait) if route.uid.endswith(':b') else (offset,1,wait)


def _position(row,route,trace,minute,blocked):
    location = _location(row,route,trace,minute,blocked)
    return location[:2] if location else None


def motion_plan(sim,row,trail):
    """Timing and the admitted road behind the rear axle for interpolation."""
    from worldseed.config import REALTIME_SECONDS_PER_GAME_MINUTE
    route = sim.state.trade_routes[row.route_id]
    trace = sim.settlement_physicalization.caravan_roads[route.physical_route_id]
    i,step,wait = _location(row,route,trace,sim.clock.minute,False)
    previous = []
    for slot in range(len(trail)+1,len(trail)+9):
        j = i-slot*step
        if not 0 <= j < len(trace.cells) or not _admitted(sim,trace.cells[j],freight=True):
            break
        previous.append(trace.cells[j])
    return wait*REALTIME_SECONDS_PER_GAME_MINUTE, tuple(previous)


def unloading_streets(physical, town, row, route, *, departure=False):
    """A porter can make a short round trip on prepared public streets during the stop."""
    if town.uid not in getattr(physical, "active_settlement_ids", ()):
        return {}
    market = physical.market_points.get(town.uid)
    trace = physical.caravan_roads.get(route.physical_route_id)
    if not market or not trace or not trace.cells:
        return {}
    if departure:
        if not route.waypoints or trace.region != route.waypoints[0]:
            return {}
        # The loading apron is at the tail of the departing train.
        origin = trace.cells[-1 if route.uid.endswith(':b') else 0]
    else:
        position = _position(row, route, trace, row.arrive_minute, False)
        if not position:
            return {}
        origin = trace.cells[position[0]]
    if abs(origin[0]-market.x) + abs(origin[1]-market.y) > 1:
        return {}
    return porter_streets(physical, town, origin)


def porter_streets(physical, town, origin):
    """Reach from one wagon or market landing, using only the local street plan."""
    plan = physical.skeleton_for(town.uid)
    if not plan:
        return {}
    roads = {tuple(p) for r in plan.roads if not r.blocked and r.condition > 0
             and r.surface != "ambush_trail" for p in r.polyline}
    if origin not in roads or not physical.passable(WorldPos(*origin, 0)):
        return {}
    distance = {origin: 0}
    pending = deque([origin])
    while pending:
        x, y = pending.popleft()
        steps = distance[x, y] + 1
        if steps > 32:
            continue
        for point in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
            if point in roads and point not in distance and physical.passable(WorldPos(*point, 0)):
                distance[point] = steps
                pending.append(point)
    return distance


def _admitted(sim, cell, *, freight=False):
    if pos_key(*cell,0) not in sim.visible_tiles_set:
        return False
    pos = WorldPos(*cell,0)
    physical = sim.settlement_physicalization
    roof = sim.building.roof_at(pos)
    if (roof and roof.condition>0) or physical.shell_at(pos):
        return False
    projection = physical.cell_at(pos)
    if projection and (projection.room_id or projection.roof_piece_id):
        return False
    tile = sim.world.prepared_tile_at(pos)
    if not tile:
        return False
    if 'water' in tile.terrain.tags or not tile.terrain.passable:
        crossing = physical.crossing_at(pos)
        if not crossing or crossing.blocked or crossing.condition <= 10:
            return False
        if crossing.kind == 'ferry':
            # Only booked freight on the exact, active crossing can ride.
            # A crew member choosing a dry roadside shoulder cannot.
            return freight and cell in crossing.cells and physical.passable(pos)
        if crossing.kind not in ('bridge','ford'):
            return False
    return physical.passable(pos)


def stop_formation(sim, row, x, y, trail, blocked, reserved):
    """At a stop, staff can stand one step beside an admitted piece of road.

    The head and freight stay on the trace. Only the exact local projection
    of the crew fans out. The same coordinates drive interaction and art.
    """
    minute = sim.clock.minute
    stopped = (blocked or minute < getattr(row,"halt_until",0)
               or minute < row.depart_minute + row.held_minutes + STOP_MINUTES
               or minute >= row.arrive_minute - STOP_MINUTES)
    if not stopped or not trail or not getattr(sim, 'resources', None):
        return stopped, None, ()
    line = ((x, y), *trail)
    people = set()
    xs, ys = zip(*line)
    bounds = (min(xs)-1, min(ys)-1, max(xs)+1, max(ys)+1, 0)
    for npc in sim.npcs.indexed_npcs_in_rect(*bounds):
        if npc.alive and npc.uid not in sim.state.interior_actors:
            people.add((npc.x,npc.y))
    people.update((a.x,a.y) for a in sim.state.creatures.near_rect(*bounds) if a.hp>0)
    # The player may approach directly from below. Do not send the speaker
    # to a different shoulder when they come within talking distance.
    occupied = reserved | people | {(sim.player_pos.x, sim.player_pos.y)}
    # Never station the speaker directly behind the tall wagon canopy.
    obscured = {(x,y-1) for x,y in people}
    for i in range(2,min(len(line),3*row.wagons+1),3):
        obscured.update((cx,cy-1) for cx,cy in line[i:i+2])

    def open_shoulder(point):
        if point in occupied or point in obscured or not _admitted(sim,point):
            return False
        pos = WorldPos(*point,0)
        if sim.building.structure_at(pos):
            return False
        if sim.settlement_physicalization.piece_def_at(pos):
            # A paved road is itself a passable settlement piece.
            cell = sim.settlement_physicalization.cell_at(pos)
            if not (cell and cell.road_ids):
                return False
        if sim.settlement_physicalization.board_at(WorldPos(point[0],point[1]+1,0)):
            return False
        feature = sim.resources.prepared_feature_at(pos,minute)
        return not feature or feature.stage == 'depleted'

    leader, crew = None, []
    for i in (0, *range(3*row.wagons+1,len(line))):
        cx, cy = line[i]
        px, py = line[i-1] if i else line[1]
        # Keep the wagon master clear of an approaching ox. Alternate the
        # escorts and porters at the back so adjacent figures do not stack.
        axis = (1,0) if py!=cy else (0,1)
        preferred = -1 if i%2 else 1
        candidates = [(cx+axis[0]*side,cy+axis[1]*side) for side in (preferred,-preferred)]
        if not i:
            # If unloading on a bend, stand alongside the yoke instead.
            candidates.extend(((px,py+1),(px-1,py),(px+1,py)))
        candidates.extend(((cx+1,cy),(cx-1,cy),(cx,cy+1),(cx,cy-1)))
        for point in dict.fromkeys(candidates):
            if not open_shoulder(point):
                continue
            occupied.add(point)
            obscured.add((point[0],point[1]-1))
            reserved.add(point)
            if not i:
                leader = point
            else:
                crew.append((i,*point))
            break
    return True, leader, tuple(crew)


def projected_trains(sim,minute):
    """Road authority for NPCs and the player. Callers apply their own sight."""
    state = sim.state
    traces = getattr(sim.settlement_physicalization,'caravan_roads',{})
    if not traces:
        return
    for road_id, trace in traces.items():
        for uid in sorted(sim.economy.freight.by_road.get(road_id,())):
            row = state.caravans.get(uid)
            if not row or row.status != 'traveling':
                continue
            route = state.trade_routes.get(row.route_id)
            if not route or route.physical_route_id != road_id:
                continue
            from .snowpack import snowbound
            blocked = closed(state,route) or snowbound(
                getattr(sim.economy,'weather',None),row,route,row.checked_minute)
            index = _position(row,route,trace,minute,blocked)
            if index:
                yield row,trace,*index,blocked


def local_trains(sim):
    """Query only journeys indexed on currently materialized road segments."""
    if sim.player_pos.z or 'player' in sim.state.interior_actors:
        return
    for row,trace,i,step,blocked in projected_trains(sim,sim.clock.minute):
        x,y = trace.cells[i]
        if not _admitted(sim,(x,y),freight=True):
            continue
        behind = []
        for slot in range(1,row.wagons*3+row.guards+row.porters+1):
            j = i-slot*step
            if not 0 <= j < len(trace.cells) or not _admitted(sim, trace.cells[j],freight=True):
                break
            behind.append(trace.cells[j])
        if 0 <= i+step < len(trace.cells):
            nx,ny = trace.cells[i+step]
            dx,dy = nx-x,ny-y
        else:
            px,py = trace.cells[i-step]
            dx,dy = x-px,y-py
        yield row,x,y,dx,dy,tuple(behind),blocked
