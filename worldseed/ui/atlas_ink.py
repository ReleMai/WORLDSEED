"""World-aligned strokes for the chart's observed streets, eaves and field marks."""
from .atlas_symbols import DARK, OUTLINE as GOLD

STROKE = (74, 49, 41)
TRACK = (235, 202, 137)
SLATE = (175, 92, 58)
TREE = (35, 84, 67)
ORE = (154, 220, 191)


def _house(pg, canvas, rect, feature, edges):
    # Join only neighboring impressions of the same roof revision. Never paint
    # a remembered shell's bounding box through unexplored cells.
    left, top, right, bottom = edges
    pg.draw.rect(canvas, SLATE, rect)
    x, y, w, h = rect
    if w >= 8:
        for dy in range(1,h,max(3,h//4)):
            pg.draw.line(canvas,(152,72,51),(x,y+dy),(x+w-1,y+dy))
        if top:
            pg.draw.rect(canvas, (226,145,89), (x,y,w,max(2,h//4)))
        if bottom:
            pg.draw.rect(canvas,(114,58,48),(x,y+h-h//4,w,h//4))
    if w >= 3:
        if top: pg.draw.line(canvas, STROKE, rect.topleft, rect.topright)
        if left: pg.draw.line(canvas, STROKE, rect.topleft, rect.bottomleft)
        if bottom: pg.draw.line(canvas, STROKE, (x,y+h-1), (x+w,y+h-1), 2)
        if right: pg.draw.line(canvas, STROKE, (x+w-1,y), (x+w-1,y+h), 2)
    if feature.kind == 'door':
        cx,cy = rect.center
        r = max(1,w//3)
        pg.draw.rect(canvas,GOLD,(cx-r,cy-r//2,2*r,r*3//2))
        pg.draw.lines(canvas,DARK,False,[(cx-r-1,cy),(cx,cy-r),(cx+r,cy)],max(1,r//2))
        pg.draw.rect(canvas,STROKE,(cx-r//3,cy+r//4,max(1,2*r//3),r))


def _fence(pg, canvas, rect, edges):
    x,y = rect.center
    r = max(1,rect.width//6)
    for end,side in zip(edges,(rect.midleft,rect.midtop,rect.midright,rect.midbottom)):
        if not end:
            pg.draw.line(canvas,STROKE,rect.center,side,max(2,r))
            pg.draw.line(canvas,TRACK,rect.center,side,max(1,r//2))
    pg.draw.rect(canvas,STROKE,(x-r,y-r,r*2,r*2))
    pg.draw.circle(canvas,TRACK,rect.center,max(1,r-1))


def _road(pg, canvas, rect, edges):
    x,y,w,h = rect
    pg.draw.rect(canvas, TRACK, rect)
    if w < 4:
        return
    for end, (a,b) in zip(edges, ((rect.topleft,rect.bottomleft),
                                   (rect.topleft,rect.topright),
                                   (rect.topright,rect.bottomright),
                                   (rect.bottomleft,rect.bottomright))):
        if end:
            pg.draw.line(canvas, (127, 96, 62), a,b, max(1,w//7))
    if w >= 10:
        pg.draw.line(canvas, (194,153,104), (x+w//4,y+h//3), (x+w//2,y+h//3))
        pg.draw.line(canvas, (194,153,104), (x+w//2,y+2*h//3), (x+3*w//4,y+2*h//3))


def _sign(pg, canvas, rect, kind):
    x,y = rect.center
    r = max(1, min(rect.w,rect.h)//2-1)
    if kind == 'tree':
        pg.draw.circle(canvas,DARK,(x,y),r)
        pg.draw.circle(canvas,TREE,(x,y),max(1,r-1))
        if r >= 4:
            pg.draw.circle(canvas,(113,170,99),(x-r//4,y-r//4),r//2)
            pg.draw.line(canvas,(240,217,144),(x,y),(x,y+r-1),max(1,r//5))
    elif kind == 'resource':
        r = max(1,2*r//3)
        points = ((x-r,y),(x,y-r),(x+r,y),(x,y+r))
        pg.draw.polygon(canvas,ORE,points)
        if r >= 3:
            pg.draw.polygon(canvas,DARK,points,max(1,r//5))
    elif kind == 'animal':
        pg.draw.circle(canvas,(119,48,43),(x,y),r)
        if r >= 4:
            pg.draw.circle(canvas,(255,230,177),(x,y+r//3),max(2,r*2//5))
            for k in (-1,0,1):
                pg.draw.circle(canvas,(255,230,177),(x+k*r//2,y-(r//3 if k else r//2)),max(1,r//5))
        else:
            pg.draw.circle(canvas,GOLD,(x,y),max(1,r//2))
    elif kind == 'crop':
        for k in (-1,0,1):
            pg.draw.line(canvas, (240,207,97),(x-r,y+k*r//2),(x+r,y+k*r//2),max(1,r//3))
    else:
        box = rect.inflate(-rect.width//3,-rect.height//3)
        pg.draw.rect(canvas, (251,218,151), box)
        if r >= 4:
            pg.draw.rect(canvas, STROKE, box, max(1,r//4))


def ink_observations(pg, state):
    canvas = state.raster
    view = state.snapshot
    w,h = canvas.get_size()
    roof = {'house','door'}
    old_clip = canvas.get_clip()
    try:
        for (x,y), rows in view.features.items():
            # Align to the same inverse projection used by pointer_cell.
            x0 = ((x-view.left)*w+view.span-1)//view.span
            x1 = ((x-view.left+1)*w+view.span-1)//view.span
            y0 = ((y-view.top)*h+view.height-1)//view.height
            y1 = ((y-view.top+1)*h+view.height-1)//view.height
            if x1<=x0 or y1<=y0:
                continue
            rect = pg.Rect(x0,y0,x1-x0,y1-y0)
            canvas.set_clip(rect)
            for feature in view.features_at(x,y,state.detailed):
                kind = feature.kind
                if kind in roof or kind in ('road','fence'):
                    group = roof if kind in roof else {kind}
                    edges = [not any(f.kind in group and f.group==feature.group
                                     for f in view.features.get(cell,()))
                             for cell in ((x-1,y),(x,y-1),(x+1,y),(x,y+1))]
                    if kind == 'road':
                        _road(pg,canvas,rect,edges)
                    elif kind == 'fence':
                        _fence(pg,canvas,rect,edges)
                    else:
                        _house(pg,canvas,rect,feature,edges)
                elif rect.w >= 3 or kind == 'animal':
                    _sign(pg,canvas,rect,kind)
    finally:
        canvas.set_clip(old_clip)
