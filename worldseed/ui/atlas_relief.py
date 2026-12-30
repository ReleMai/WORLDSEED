"""Cartographic shading and contours for a detached rectangular atlas view."""
from __future__ import annotations

from collections import Counter
from math import ceil

from worldseed.presentation.gpu_ground import SURFACE_DETAIL
from worldseed.systems.livery import color as livery_color
from worldseed.world.region_blocks import region_coords

UNKNOWN = (18, 32, 38)
RELIEF_RAMP = ((66, 129, 119), (126, 163, 107), (196, 183, 123),
               (189, 139, 89), (227, 211, 174))
WEATHER_COLORS = {
    'rain': (74, 153, 245), 'snow': (204, 231, 253), 'storm': (159, 122, 219),
    'fog': (189, 200, 199), 'cloudy': (119, 149, 159), 'wind': (103, 197, 189),
    'clear': (237, 206, 124)
}


def _mix(a, b, weight):
    return tuple(round(x + (y-x)*weight) for x,y in zip(a,b))


def _dominant(tids, water):
    if len(tids) == 1:
        return tids[0]
    # Preserve narrow watercourses in distant samples. Bank ribbons should
    # not displace ordinary land on the opposite side of the channel.
    wet = [t for t in tids if t in water]
    if len(wet)*4 >= len(tids):
        counts = Counter(wet)
    else:
        counts = Counter(t for t in tids if t not in {'core:riverbank','core:floodplain'}) or Counter(tids)
    return max(counts, key=lambda t: (counts[t], t))


def _relief_color(height, low, high):
    t = max(0., min(1., (height-low) / max(1,high-low))) * (len(RELIEF_RAMP)-1)
    index = min(int(t), len(RELIEF_RAMP)-2)
    return _mix(RELIEF_RAMP[index], RELIEF_RAMP[index+1], t-index)


def _weather_color(sample):
    if not sample:
        return 0,0,0,0
    kind = sample.get('kind','clear')
    shade = WEATHER_COLORS.get(kind, WEATHER_COLORS['clear'])
    opacity = {'rain': 75 + 8*sample.get('rain',0), 'snow': 137,
               'fog': 61 + sample.get('fog',0), 'storm': 165}.get(kind,25)
    return (*shade,int(opacity))


def _interval(low, high):
    # Round contour spacing to a readable number of survey units.
    return next((i for i in (10,20,25,50,100,200,250,500,1000,2000,2500,5000)
                 if i*12 >= high-low), 10000)


def _contours(pg, canvas, heights, scale_x, scale_y, interval, *, shore=False, font=None):
    """March over four known non-water samples only, never bridge a gap."""
    labels = {}
    margin = canvas.get_rect().inflate(-140,-120)
    for (x,y), a in heights.items():
        b,c,d = heights.get((x+1,y)), heights.get((x+1,y+1)), heights.get((x,y+1))
        if None in (b,c,d):
            continue
        lo,hi = min(a,b,c,d),max(a,b,c,d)
        first = (lo//interval+1)*interval
        if first > hi:
            continue
        edges = ((a,b,0,0,1,0), (b,c,1,0,0,1), (c,d,1,1,-1,0), (d,a,0,1,0,-1))
        for level in ((1,) if shore else range(first, hi+1, interval)):
            points = []
            for v,w,u,t,dx,dy in edges:
                if (v < level) != (w < level):
                    f = (level-v)/(w-v)
                    points.append(((x+.5+u+f*dx)*scale_x,(y+.5+t+f*dy)*scale_y))
            if len(points)==4 and (a < level) == (a+b+c+d < 4*level):
                points = points[1:]+points[:1]
            color = (58,69,58) if level%(5*interval)==0 else (103,106,76)
            if shore:
                color = (178,218,209)
            for i in range(0,len(points)-1,2):
                pg.draw.aaline(canvas, color, points[i],points[i+1])
            if font and points and level%(2*interval)==0 and margin.collidepoint(points[0]):
                # One candidate per index contour, away from the map edges.
                px,py = points[0]
                distance = abs(px-margin.centerx) + abs(py-margin.centery)
                candidate = (distance,round(px),round(py))
                if level not in labels or candidate<labels[level]:
                    labels[level] = candidate
    occupied = []
    for level,(_,px,py) in labels.items():
        text = font.render(f'{level:,}',True,(34,51,43))
        box = text.get_rect(center=(px,py)).inflate(10,2)
        if any(box.colliderect(other) for other in occupied):
            continue
        if not all((int(i/scale_x),int(j/scale_y)) in heights
                   for i in (box.left,box.right) for j in (box.top,box.bottom)):
            continue
        occupied.append(box.inflate(110,85))
        pg.draw.rect(canvas,(229,221,186),box,border_radius=6)
        canvas.blit(text,text.get_rect(center=box.center))


def _land_detail(art, canvas, cells, view, water, scale_x, scale_y):
    """Subtle, world-anchored photographic texture and water hatching."""
    pg = art.pg
    if min(scale_x,scale_y)<4:
        return
    side = round(12*min(scale_x,scale_y))
    side = min(768,max(64,side))
    tile_px = side//12
    side = tile_px*12
    # Pad the repeated source once. No untextured strip at a wrap boundary.
    border = ceil(max(scale_x,scale_y))
    edge = side+border
    # Keep one decoded size per material. Dragging shifts the source window.
    from pathlib import Path
    for (i,j), (tid,x,y) in cells.items():
        x0,y0 = ceil(i*scale_x),ceil(j*scale_y)
        dx,dy = ceil((i+1)*scale_x)-x0,ceil((j+1)*scale_y)-y0
        if tid in water:
            if min(dx,dy)>8 and (x+2*y)%3==0:
                cx,cy = x0+dx//2,y0+dy//2
                color = _mix(canvas.get_at((cx,cy))[:3], (199,246,232),.32)
                pg.draw.line(canvas,color,(cx-dx//4,cy),(cx+dx//4,cy-1))
                pg.draw.line(canvas,color,(cx-dx//7,cy+3),(cx+dx//7,cy+3))
            continue
        material = SURFACE_DETAIL.get(tid)
        if material is None:
            continue
        old = art.textures.get(material)
        if old is None and material in art.textures:
            continue
        if old is None or old.get_width()!=edge:
            root = Path(__file__).resolve().parents[1] / 'assets' / 'ground'
            try:
                source = pg.image.load(str(root / f'{material}_diff_1k.jpg'))
            except (pg.error, OSError):
                # Some SDL builds cannot decode JPEG. Keep the terrain tint
                # and skip this optional texture for the rest of this atlas.
                art.textures[material] = None
                continue
            tile = pg.transform.smoothscale(source,(side,side))
            old = pg.Surface((edge,edge))
            for ox in range(0,edge,side):
                for oy in range(0,edge,side):
                    old.blit(tile,(ox,oy))
            old.set_alpha(32)
            art.textures[material] = old
        sx = (round(view.left*scale_x)+x0)%side
        sy = (round(view.top*scale_y)+y0)%side
        canvas.blit(old, (x0,y0), (sx,sy,dx,dy))


def render_landscape(art, survey, registry, size, style, weather, *, contour_font=None, influence=False):
    view,pg = survey.view,art.pg
    water = {tid for tid,row in registry.terrains.items() if 'water' in row.tags}
    stride = max(1,ceil(max(view.span,view.height)/512))
    raster_size = (ceil(view.span/stride),ceil(view.height/stride))
    # Only shading is reduced at distant scales. Keep a cell-exact mask
    # even when several source cells contribute to a single color sample.
    uncharted = pg.Surface((view.span,view.height),pg.SRCALPHA)
    uncharted.fill((*UNKNOWN,255))
    tints = {region:(*livery_color(row.faction_id), 78+min(100,row.strength))
             for region,row in view.influence.items()} if influence else {}
    buckets, cells = {}, {}
    for x,y,tid in view.cells():
        tint = tints.get(region_coords(x,y), (0,0,0,0)) if tints else (0,0,0,0)
        uncharted.set_at((x-view.left,y-view.top),tint)
        index = ((x-view.left)//stride,(y-view.top)//stride)
        if stride==1:
            cells[index] = (tid,x,y)
        else:
            buckets.setdefault(index,[]).append((tid,x,y))
    for index,group in buckets.items():
        dominant = _dominant([g[0] for g in group],water)
        cells[index] = next(g for g in group if g[0]==dominant)
    heights = {}
    palette = {}
    for index,(tid,x,y) in cells.items():
        if tid not in palette:
            ink = art.color(tid,registry)
            palette[tid] = ink if style!='terrain' else _mix(
                ink, (108,147,150) if tid in water else (224,199,147),
                .42 if tid in water else .48)
        if tid not in water:
            h = survey.relief_at(x,y)
            if h is not None:
                heights[index] = h
    low,high = min(heights.values(),default=0),max(heights.values(),default=0)
    interval = _interval(low,high)
    topo = style=='topo'
    base = pg.Surface(raster_size)
    base.fill(UNKNOWN)
    fronts = pg.Surface(raster_size,pg.SRCALPHA) if weather else None
    shores = {}
    for (i,j),(tid,x,y) in cells.items():
        color = palette[tid]
        height = heights.get((i,j))
        if height is not None:
            if topo:
                color = _relief_color(height, low, high)
            # Survey derivatives under north-west light. Missing neighbors have
            # the same height as the sample, so fog never adds a cliff.
            gradient = (heights.get((i+1,j),height) - heights.get((i-1,j),height) +
                        heights.get((i,j+1),height) - heights.get((i,j-1),height))
            gain = 1.07 + max(-.24,min(.22,gradient/(160.*stride)))
            color = tuple(min(255,round(c*gain)) for c in color)
        elif topo and tid not in water:
            color = _mix(color,(127,133,119),.73)
        if weather:
            fronts.set_at((i,j),_weather_color(survey.weather_at(x,y)))
        base.set_at((i,j),color)
        if view.span<=512:
            shores[i,j] = 2 if tid in water else 0
    # Center bilinear shading on cell centers, then restore the nearest-cell
    # discovery mask at the end. No color can spread into a missing tile.
    canvas = pg.transform.scale(base,size)
    if size[0] > raster_size[0]*2:
        pad_x,pad_y = round(size[0]/raster_size[0]),round(size[1]/raster_size[1])
        soft = pg.transform.smoothscale(base,(size[0]-pad_x,size[1]-pad_y))
        soft.set_alpha(180)
        canvas.blit(soft,(pad_x//2,pad_y//2))
    scale_x,scale_y = size[0]/raster_size[0],size[1]/raster_size[1]
    if topo:
        _contours(pg,canvas,heights,scale_x,scale_y,interval,font=contour_font if not weather else None)
    else:
        _land_detail(art,canvas,cells,view,water,scale_x,scale_y)
    if shores:
        _contours(pg,canvas,shores,scale_x,scale_y,1,shore=True)
    if weather and survey.observations:
        # Soften the display of coarsely sampled fronts. Inspection always
        # reports a real regional sample, not an interpolated weather event.
        small = pg.transform.smoothscale(fronts,(max(2,2*view.span//survey.step),
                                                max(2,2*view.height//survey.step)))
        canvas.blit(pg.transform.smoothscale(small,size),(0,0))
    canvas.blit(pg.transform.scale(uncharted,size),(0,0))
    return canvas, (low,high,interval) if heights else None
