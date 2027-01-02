"""Version 23. Reserve the public approaches and selling rows before infill."""
from collections import deque

from worldseed.world.regional_plan import RoadSegmentPlan, stable_plan_uid
from .settlement_streets import _neighbors


def distance(p, q):
    return abs(p[0]-q[0]) + abs(p[1]-q[1])


def _line(a, b):
    """Cardinal raster of a short chamfer, including its first endpoint only."""
    x, y = a
    while (x, y) != b:
        yield x, y
        if abs(b[0]-x) >= abs(b[1]-y):
            x += 1 if b[0] > x else -1
        else:
            y += 1 if b[1] > y else -1


def perimeter(center, w, h):
    x, y = center
    cut = min(w, h)//3
    vertices = [(x-w+cut, y-h), (x+w-cut, y-h), (x+w, y-h+cut),
                (x+w, y+h-cut), (x+w-cut, y+h), (x-w+cut, y+h),
                (x-w, y+h-cut), (x-w, y-h+cut)]
    return [p for a,b in zip(vertices, vertices[1:]+vertices[:1]) for p in _line(a,b)]


def _lane(d, roads, network, name, path):
    key = stable_plan_uid('road', d.plan.uid, name, path)
    roads.append(RoadSegmentPlan(key, settlement_plan_id=d.plan.uid,
                 road_class='road', polyline=path,
                 surface='cobble' if d.paved else 'packed_earth'))
    network.update(path)


def _links(d, roads, network, dry):
    """Close short lane gaps and turn dead ends toward a nearby cross street."""
    ends = sorted(p for p in network if sum(q in network for q in _neighbors(p)) == 1)
    for start in ends:
        if start in d.plan.gateway_cells or sum(q in network for q in _neighbors(start)) != 1:
            continue
        # A corner or detour must buy a new connection. Don't pave the shoulder
        # beside the incoming lane or cut across a working yard.
        prev = next(q for q in _neighbors(start) if q in network)
        choices = []
        for step in _neighbors(start):
            if step == prev:
                continue
            dx, dy = step[0]-start[0], step[1]-start[1]
            path = [start]
            for n in range(1, 9):
                x, y = start[0]+dx*n, start[1]+dy*n
                p = x,y
                if p in network:
                    if n >= 2 and p not in d.wall:
                        choices.append((n, path+[p]))
                    break
                if not dry(p):
                    break
                path.append(p)
                for sign in (-1,1):
                    for k in range(1, min(6,10-n)):
                        q = x-dy*k*sign, y+dx*k*sign
                        if q in network:
                            if n >= 2 and k <= n and q not in d.wall and distance(prev,q) > n:
                                choices.append((n+k+2, path[:-1]+list(_line(p,q))+[q]))
                            break
                        if not dry(q):
                            break
        if choices:
            _lane(d, roads, network, 'corner', min(choices)[1])


def _court(d, network, dry, trade):
    """Prefer actual through traffic and cheap dry frontage. Keep a market street
    when water or slopes leave too little ground for a complete circuit."""
    primary = {p for p in network if distance(p, d.center) <= 18}
    # Test two cells out so a second lane alone cannot invent a junction.
    def arms(x, y):
        return sum((x+dx,y+dy) in network and (x+2*dx,y+2*dy) in network
                   for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)))
    junctions = [p for p in sorted(primary) if arms(*p) >= 3 and dry(p)]
    def traffic(p):
        env = d.planner._env(*p)
        return 3*distance(p, d.center) + env.slope + 2*env.flood_risk + sum(
            distance(p, gate) for gate in trade)//max(1,len(trade))
    choices = sorted(junctions or [p for p in sorted(primary) if dry(p)],
                     key=traffic)[:12] or [d.center]
    # The centre of the circuit may be beside the main street. Lane crossings
    # on opposite sides provide through access without forcing a radial grid.
    radii = (10,8,6) if d.urban else (8,6,5)
    best = None
    for focus in choices:
        for r in radii:
            w,h = (r+2,r) if d.long_axis_x else (r,r+2)
            line = perimeter(focus,w,h)
            joints = set(line) & network
            if len(joints) < 2 or not all(map(dry,line)):
                continue
            if not any(distance(p,min(joints)) >= r for p in joints):
                continue
            envs = [d.planner._env(*p) for p in line[::4]]
            cost = sum(e.slope + e.flood_risk*2 for e in envs)//len(envs)
            score = traffic(focus)+cost+abs(len(joints)-6)-r
            candidate = score, focus, line
            if best is None or candidate < best:
                best = candidate
    return (best[1], best[2]) if best else (choices[0], [])


def _stalls(d, network, busy, dry, loop):
    """Choose runs of three-cell frontages. The clear strip faces the street."""
    target = {'hamlet':4,'village':7,'town':12,'city':21}[d.plan.rank]
    options = []
    # A walking distance keeps leases on this bank of a river and inside gates.
    steps = {d.exchange:0}
    queue = deque(steps)
    while queue:
        p = queue.popleft()
        if steps[p] >= 30:
            continue
        for q in _neighbors(p):
            if q in network and q not in steps and q not in d.wall:
                steps[q] = steps[p]+1
                queue.append(q)
    for gate, depth in steps.items():
        x,y = gate
        for dx,dy in ((0,-1),(0,1),(1,0),(-1,0)):
            if not all((x-dy*i,y+dx*i) in network for i in (-1,1)):
                continue
            cells = [(x+dx*n-dy*i,y+dy*n+dx*i) for n in (1,2) for i in (-1,0,1)]
            if any(p in busy or not dry(p) for p in cells):
                continue
            # Prefer the inside of the market circuit. Keep a low approach to
            # the counter and clear the ends of pedestrian crossings.
            score = depth + (0 if gate in loop else 18)
            if distance(cells[4],d.exchange) < distance(gate,d.exchange):
                score -= 6
            if sum(p in network for p in _neighbors(gate)) > 2:
                score += 9
            options.append((score, gate, dx, dy, cells))
    chosen = []
    while options and len(chosen) < target:
        def rank(option):
            cost, gate, dx, dy, _ = option
            pair = any((dx,dy)==face and distance(gate,other)==4 for other,face,_ in chosen)
            return (cost - 24*pair, gate, dx, dy)
        _, gate, dx, dy, cells = min(options,key=rank)
        chosen.append((gate,(dx,dy),cells))
        busy.update(cells)
        options = [r for r in options if distance(gate,r[1]) >= 4 and busy.isdisjoint(r[4])]
    return [(gate,cells) for gate,_,cells in chosen]


def _bank(d, network, parcels):
    """Prefer a real landing, then a safe dry street near a lake or coast."""
    for lot in parcels:
        if lot.purpose == 'dock':
            return min(lot.cells, key=lambda p: (distance(p, d.center), p))
    # Reuse the environment samples already needed for streets. Sample
    # cross-sections, not every cell of a large coast or river basin.
    candidates = []
    for x,y in sorted(network, key=lambda p:(distance(p,d.center),p))[:512]:
        if (x+y)%3 or (x,y) in d.wall:
            continue
        env = d.planner._env(x,y)
        if not env or env.open_water or env.flood_risk > 60 or env.slope > 50:
            continue
        if any((bank := d.planner._env(a,b)) and bank.open_water
               for a,b in ((x-5,y),(x+5,y),(x,y+5),(x,y-5))
               if d.bounds[0] <= a <= d.bounds[2] and d.bounds[1] <= b <= d.bounds[3]):
            candidates.append((env.flood_risk*2+env.slope+distance((x,y),d.center), (x,y)))
    return min(candidates)[1] if candidates else None


def survey(d, roads, network, occupied, reserved, resources, farm, parcels):
    d.sources = dict(resources)
    if farm:
        d.sources['farming'] = farm
    d.exchange = d.center
    d.booths = []
    if not network or d.plan.rank == 'homestead':
        return
    left,top,right,bottom = d.bounds
    blocked = reserved | d.wall | (occupied - set(d.plan.common_cells))
    def dry(p):
        return (left <= p[0] <= right and top <= p[1] <= bottom and
                p not in blocked and d.planner._legal(*p))
    _links(d,roads,network,dry)
    trade = list(d.plan.gateway_cells) + list(d.sources.values())
    d.bank = _bank(d, network, parcels)
    if d.bank:
        trade.append(d.bank)
    d.exchange, loop = _court(d,network,dry,trade)
    if loop:
        _lane(d,roads,network,'market-ring',loop+[loop[0]])
    if d.exchange not in network:
        d.exchange = min(network, key=lambda p:(distance(d.center,p),p))
    busy = network | occupied | blocked
    d.booths = _stalls(d,network,busy,dry,set(loop))
    for _,cells in d.booths:
        occupied.update(cells)
    if d.plan.version >= 26:
        # The circuit is a public square, including the open ground between
        # the stalls. A vacant pitch must not become residential infill.
        if loop:
            xs, ys = zip(*loop)
            occupied.update((x,y) for y in range(min(ys), max(ys)+1)
                             for x in range(min(xs), max(xs)+1))
        for _,cells in d.booths:
            occupied.update(q for cell in cells for q in _neighbors(cell))
