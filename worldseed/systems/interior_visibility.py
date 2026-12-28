"""Authoritative, bounded 500-unit indoor exploration visibility.

Never mutates a plan, consults exterior terrain, or discovers private rooms.
The same conservative convex wall-fan test used for GPU sight gates saved
indoor floor memory. A single integer cell index identifies one fixed 0.5m
square of a *specific* persisted InteriorPlan (and thus a specific floor).
"""
from __future__ import annotations

from math import ceil
from functools import lru_cache

from worldseed.systems.illumination import detection_scale, indoor_light, segment_clear

GRID = 500
MAX_MEMORY_CELLS = 4096
MAX_SIGHT_RADIUS = 12000
DETAIL_GRID = GRID//4
MAX_SIGHT_RECTS = 1024
# Interior geometry is still wall-occluded. Do not reuse NPC detection scale
# for the player's near-black navigation: that kept even firelit rooms at ~3m.
MIN_PLAYER_SIGHT_RADIUS = 5500


def player_sight_radius(light):
    return max(MIN_PLAYER_SIGHT_RADIUS,
        MAX_SIGHT_RADIUS*detection_scale(light)//65535)


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _scalar_xy(points):
    # Corrupted/legacy geometry can contain nested tuple coordinates.
    # A malformed observation must not crash an active Windows game.
    return all(isinstance(point, tuple) and len(point)==2 and
               all(type(value) in (int,float) for value in point)
               for point in points)


def _hull(points):
    if not _scalar_xy(points):
        return ()  # fail closed; never reveal hidden floor using bad geometry
    return _trusted_hull(points)


def _trusted_hull(points):
    """Internal hull after request validation, without repeating type scans."""
    points = sorted(set(points))
    halves = []
    for values in (points, list(reversed(points))):
        half = []
        for point in values:
            while len(half) > 1 and _cross(half[-2], half[-1], point) <= 0:
                half.pop()
            half.append(point)
        halves.append(half[:-1])
    return tuple(halves[0] + halves[1])


def _intersects_wall(polygon, wall):
    ax, ay, bx, by = wall
    bx -= 1
    by -= 1
    axes = [(1, 0), (0, 1)]
    axes.extend((b[1]-a[1], a[0]-b[0])
                for a, b in zip(polygon, (*polygon[1:], polygon[0])))
    for dx, dy in axes:
        # An axis-aligned wall's extrema are its signed support corners.
        # Avoid allocating/projecting four wall vertices for every SAT axis.
        low = (ax if dx >= 0 else bx)*dx + (ay if dy >= 0 else by)*dy
        high = (bx if dx >= 0 else ax)*dx + (by if dy >= 0 else ay)*dy
        first = polygon[0][0]*dx + polygon[0][1]*dy
        pmin = pmax = first
        for x,y in polygon[1:]:
            value=x*dx+y*dy
            if value < pmin:pmin=value
            if value > pmax:pmax=value
        if pmax < low or high < pmin:
            return False
    return True


def _rect_visible(px, py, bounds, walls):
    """An entire floor rectangle must have an unobstructed wall fan."""
    if not isinstance(bounds, tuple) or len(bounds)!=4:
        return False
    a, b, c, d = bounds
    if not _scalar_xy(((px,py),(a,b),(c,d))):
        return False
    return _trusted_rect_visible(px,py,bounds,walls)


def _trusted_rect_visible(px,py,bounds,walls):
    a,b,c,d=bounds
    c-=1
    d-=1
    # Modded one-unit edge cells can have a degenerate fan; preserve their
    # existing fail-closed behavior even when there are no candidate walls.
    if c<=a or d<=b:
        polygon=_trusted_hull(((px,py),(a,b),(c,b),(c,d),(a,d)))
        return len(polygon)>=3 and not any(_intersects_wall(polygon,w) for w in walls)
    left, right = min(px, a), max(px, c)
    top, bottom = min(py, b), max(py, d)
    # The fan is the hull of one point and an axis-aligned rectangle.
    # Once their bounding boxes overlap, only its two tangent edges can
    # separate a wall. Use the wall's signed support corners on those two
    # axes rather than constructing the polygon and projecting every vertex.
    for x, y, x1, y1 in walls:
        if x > right or x1-1 < left or y > bottom or y1-1 < top:
            continue
        if px<a:
            u,v=(c if py<b else a),b
            w,h=(c if py>d else a),d
        elif px>c:
            u,v=(a if py>d else c),d
            w,h=(a if py<b else c),b
        elif py<b:
            u,v,w,h=c,b,a,b
        elif py>d:
            u,v,w,h=a,d,c,d
        else:
            return False
        # A wall tangent to either edge blocks sight.
        if (u-px)*((y1-1 if u>=px else y)-py) < (v-py)*((x if v>=py else x1-1)-px):
            continue
        if (w-px)*((y if w>=px else y1-1)-py) > (h-py)*((x1-1 if h>=py else x)-px):
            continue
        return False
    return True


def modular_home(plan):
    return getattr(plan,"layout_id","") == "core:modular_home"


def _local_walls(plan,px,py):
    # Any admissible fan is entirely within the sight square. Include walls
    # up to the light radius beyond it so lamp occlusion is conservative too.
    if not modular_home(plan):
        return tuple((w.x,w.y,w.x+w.w,w.y+w.h) for w in plan.walls)
    span=MAX_SIGHT_RADIUS * 3
    return tuple((w.x,w.y,w.x+w.w,w.y+w.h) for w in plan.walls
                 if w.x<=px+span and w.y<=py+span and w.x+w.w>=px-span and w.y+w.h>=py-span)


def grid_columns(plan):
    return (plan.width + GRID - 1)//GRID


def grid_rect(plan, index):
    """Saved cell indices are plan-local; invalid or oversized values stay hidden."""
    cols = grid_columns(plan)
    if cols <= 0 or type(index) is not int or index < 0:
        return None
    x, y = (index % cols)*GRID, (index // cols)*GRID
    if x >= plan.width or y >= plan.height:
        return None
    return (x, y, min(plan.width, x+GRID), min(plan.height, y+GRID))


def visible_grid_cells(plan, px, py, minute, ambient_light, sources=()):
    """Compute only the bounded viewer neighborhood, not all saved floors.

    These deterministic whole-rectangle checks are at least as conservative as
    the renderer's wall/light admission. No actor, fixture or room name is saved.
    """
    cols = grid_columns(plan)
    rows = (plan.height + GRID - 1)//GRID
    if cols*rows <= 0 or (not modular_home(plan) and (cols*rows > MAX_MEMORY_CELLS or len(plan.walls)>256)):
        return ()
    walls = tuple((w.x, w.y, w.x+w.w, w.y+w.h) for w in plan.walls)
    r = MAX_SIGHT_RADIUS
    discovered = []
    for cy in range(max(0,(py-r)//GRID), min(rows,(py+r)//GRID+2)):
        for cx in range(max(0,(px-r)//GRID), min(cols,(px+r)//GRID+2)):
            rect = grid_rect(plan, cy*cols+cx)
            if rect is None:
                continue
            a,b,c,d=rect
            corners=((a,b),(c-1,b),(c-1,d-1),(a,d-1))
            # Reject on maximum sight radius before evaluating expensive lighting.
            if any((x-px)**2+(y-py)**2 > r*r for x,y in corners):
                continue
            if not _rect_visible(px,py,rect,walls):
                continue
            authorized=True
            for x,y in corners:
                light=indoor_light(plan,x,y,minute,ambient_light=ambient_light,sources=sources)
                radius=player_sight_radius(light)
                if (x-px)**2+(y-py)**2>radius*radius:
                    authorized=False
                    break
            if authorized:
                discovered.append(cy*cols+cx)
    return tuple(discovered)


def visible_floor_rects(plan, px, py, minute, ambient_light, sources=(), *, viewport=None):
    """World-aligned LOS patches, refined only along walls and sight edges.

    A patch is admitted only when its complete convex fan clears every wall.
    Refining rejected boundary patches removes large stair steps without
    sampling away thin partitions or granting sight through a private room.
    The returned geometry is pure and shared by observation and presentation.
    """
    if not _scalar_xy(((px,py),)):
        return ()  # no malformed interior sight request may reach the hull
    cols = grid_columns(plan)
    rows = (plan.height+GRID-1)//GRID
    if cols*rows <= 0 or (not modular_home(plan) and (cols*rows > MAX_MEMORY_CELLS or len(plan.walls)>256)):
        return ()
    walls = _local_walls(plan,px,py)
    if getattr(plan, "version", 0) == 5:
        from worldseed.systems.interior_expansion import floor_voids
        walls += tuple((w.x, w.y, w.x+w.w, w.y+w.h) for w in floor_voids(plan))
    # Two recent exact requests cover simulation observation and rendering.
    # Geometry and lights are value keys: edits invalidate immediately, and
    # no plan/state object survives in this bounded ephemeral cache.
    args = plan.width,plan.height,walls,px,py,ambient_light,tuple(sources)[:64]
    # Typical rooms fit almost entirely onscreen. Simulation observation
    # already computed this exact fan; crop it without changing admission.
    # A capped result needs the original viewport-specific prioritization.
    if viewport and viewport==(0,0,plan.width,plan.height):
        viewport=None
    if viewport and (cols*rows <= MAX_SIGHT_RECTS or modular_home(plan)):
        complete = _visible_floor_rects(*args,None)
        if len(complete) < MAX_SIGHT_RECTS:
            left,top,right,bottom=viewport
            return tuple(r for r in complete if r[2]>left and r[0]<right and r[3]>top and r[1]<bottom)
    return _visible_floor_rects(*args,viewport)


@lru_cache(maxsize=2)
def _light_field(width,height,walls,ambient_light,sources):
    """Stationary lights are independent of the viewer's exact foot position."""
    from types import SimpleNamespace
    plan=SimpleNamespace(width=width,height=height,
        walls=tuple(SimpleNamespace(x=a,y=b,w=c-a,h=d-b) for a,b,c,d in walls))

    @lru_cache(maxsize=16384)
    def radius_squared(x,y):
        light=indoor_light(plan,x,y,0,ambient_light=ambient_light,sources=sources)
        return player_sight_radius(light)**2

    return plan, radius_squared


@lru_cache(maxsize=2)
def _visible_floor_rects(width,height,walls,px,py,ambient_light,sources,viewport):
    from worldseed.systems.illumination import lighting_catalog
    plan, radius_squared = _light_field(width,height,walls,ambient_light,sources)
    cols=(width+GRID-1)//GRID
    rows=(height+GRID-1)//GRID
    ambient=max(0,min(65535,int(ambient_light)))*lighting_catalog()['indoor_ambient_percent']//100
    ambient_radius=player_sight_radius(ambient)
    near=ambient_radius**2
    far=MAX_SIGHT_RADIUS**2
    left,top,right,bottom = viewport or (0,0,width,height)
    left,top = max(0,left,px-MAX_SIGHT_RADIUS), max(0,top,py-MAX_SIGHT_RADIUS)
    right,bottom = min(width,right,px+MAX_SIGHT_RADIUS+1), min(height,bottom,py+MAX_SIGHT_RADIUS+1)
    def in_reach(x,y):
        distance = (x-px)**2+(y-py)**2
        if distance > far:
            return False
        # Point lights can only increase reach. Near-floor navigation already
        # fits inside the ambient radius, regardless of lamp occlusion.
        if distance <= near:
            return True
        return bool(sources) and distance <= radius_squared(x,y)
    # A continuous wall across the entire fan blocks every child patch.
    # Split the plane into four groups of rectangular, fully hidden spans.
    # Off-axis shadows still take the exact tangent test below.
    barriers=[]
    for x,y,u,v in walls:
        if y<=py<v:
            if x>px: barriers.append((x,y,width,v))
            if u<=px: barriers.append((0,y,u,v))
        if x<=px<u:
            if y>py: barriers.append((x,y,u,height))
            if v<=py: barriers.append((x,0,u,v))
    admitted=[]
    def visit(rect):
        a,b,c,d=rect
        if c <= left or a >= right or d <= top or b >= bottom:
            return
        for x,y,u,v in barriers:
            if x<=a and c<=u and y<=b and d<=v:
                return
        # No corner or centre probe can reach beyond this circle. Check
        # the closest point before testing the four corners individually.
        dx=a-px if px<a else px-c+1 if px>=c else 0
        dy=b-py if py<b else py-d+1 if py>=d else 0
        if dx*dx+dy*dy > (far if sources else near):
            return
        # Keep the four reach decisions for the refinement probes below.
        ne, nw = in_reach(c-1,b), in_reach(a,b)
        se, sw = in_reach(c-1,d-1), in_reach(a,d-1)
        if ne and nw and se and sw and _trusted_rect_visible(px,py,rect,walls):
            admitted.append(rect)
            return
        if max(c-a,d-b) <= DETAIL_GRID:
            return
        # Hidden rooms normally fail here, avoiding a recursive scan of their
        # entire floor. This rejection is conservative: missing a narrow
        # sliver can hide pixels, but cannot reveal an unobserved one.
        cx,cy=(a+c)//2,(b+d)//2
        if not ((nw and segment_clear(plan,px,py,a,b))
                or (ne and segment_clear(plan,px,py,c-1,b))
                or (se and segment_clear(plan,px,py,c-1,d-1))
                or (sw and segment_clear(plan,px,py,a,d-1))
                or (in_reach(cx,cy) and segment_clear(plan,px,py,cx,cy))):
            return
        mid_x,min_y = min(c,a+(c-a+1)//2), min(d,b+(d-b+1)//2)
        for x0,x1 in ((a,mid_x),(mid_x,c)):
            for y0,y1 in ((b,min_y),(min_y,d)):
                if x0 < x1 and y0 < y1:
                    visit((x0,y0,x1,y1))
    for cy in range(max(0,top//GRID), min(rows,(bottom+GRID-1)//GRID)):
        for cx in range(max(0,left//GRID), min(cols,(right+GRID-1)//GRID)):
            visit(grid_rect(plan,cy*cols+cx))
    if len(admitted) > MAX_SIGHT_RECTS:
        admitted.sort(key=lambda r: (((r[0]+r[2])//2-px)**2+((r[1]+r[3])//2-py)**2,r))
        admitted=admitted[:MAX_SIGHT_RECTS]
    return tuple(sorted(admitted,key=lambda r:(r[1],r[0],r[3],r[2])))


def remember_floor_rects(plan, rects):
    """Compact observed geometry at a simulation boundary; never from a view."""
    cols=grid_columns(plan)
    known=set(plan.explored_cells)
    limit=cols*((plan.height+GRID-1)//GRID) if modular_home(plan) else MAX_MEMORY_CELLS
    detail=dict(plan.explored_detail)
    for a,b,c,d in rects:
        index=(b//GRID)*cols+a//GRID
        if index in known:
            continue
        base=grid_rect(plan,index)
        if base is None:
            continue
        if (a,b,c,d) == base:
            known.add(index)
            detail.pop(str(index),None)
            continue
        mask=detail.get(str(index),0)
        for sy in range(4):
            for sx in range(4):
                x,y=base[0]+sx*DETAIL_GRID,base[1]+sy*DETAIL_GRID
                x1,y1=min(base[2],x+DETAIL_GRID),min(base[3],y+DETAIL_GRID)
                # Odd modded plan dimensions can create smaller edge cells.
                # Remember only complete subcells, never round discovery out.
                if a <= x < x1 <= c and b <= y < y1 <= d:
                    mask |= 1 << (sy*4+sx)
        if mask == 65535:
            known.add(index)
            detail.pop(str(index),None)
        elif mask and 0 <= index < limit:
            detail[str(index)]=mask
    plan.explored_cells=sorted(known)[:MAX_MEMORY_CELLS]
    if len(detail)>MAX_MEMORY_CELLS:
        detail=dict(sorted(detail.items(),key=lambda row:int(row[0]))[:MAX_MEMORY_CELLS])
    plan.explored_detail=detail


def remembered_floor_rects(plan):
    """Read only saved geometry, without consulting live walls or furniture."""
    return iter(_saved_rects(plan.width,plan.height,tuple(getattr(plan,'explored_cells',())),
                            tuple(getattr(plan,'explored_detail',{}).items())))


@lru_cache(maxsize=2)
def _saved_rects(width,height,indices,detail):
    # Repeated walking through a known room only changes the live fan.
    from types import SimpleNamespace
    plan=SimpleNamespace(width=width,height=height)
    known=set(indices)
    rects=[]
    for index in sorted(known):
        rect=grid_rect(plan,index)
        if rect:
            rects.append(rect)
    for index,mask in sorted(detail,key=lambda row:int(row[0])):
        if int(index) in known:
            continue
        rect=grid_rect(plan,int(index))
        if rect is None:
            continue
        a,b,c,d=rect
        for sy in range(4):
            for sx in range(4):
                if mask & (1 << (sy*4+sx)):
                    sub=(a+sx*DETAIL_GRID,b+sy*DETAIL_GRID,min(c,a+(sx+1)*DETAIL_GRID),min(d,b+(sy+1)*DETAIL_GRID))
                    if sub[0] < sub[2] and sub[1] < sub[3]:
                        rects.append(sub)
    return tuple(rects)
