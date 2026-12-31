"""Political ink on surveyed land. No territory is created by the chart."""
from __future__ import annotations

from worldseed.systems.livery import color
from worldseed.world.hex_grid import in_bounds
from worldseed.world.region_blocks import REGION_SIZE, region_coords

from .atlas_symbols import DARK, EDGE, OUTLINE, PANEL
from .atlas_travel import _vertices

WILD = (127, 174, 129)
CONTEST = (255, 189, 78)


def paint(row):
    return color(row.faction_id) if row.faction_id else WILD


def land_at(view,registry,x,y):
    terrain = registry.terrains.get(view.terrain_at(x,y))
    if terrain and 'water' not in terrain.tags:
        return view.influence.get(region_coords(x,y))


def _fronts(regions):
    """Give each shared edge to the claim on its west or north."""
    for (rx,ry),row in regions.items():
        for dx,dy in ((1,0),(0,1)):
            other = regions.get((rx+dx,ry+dy))
            if other and (row.faction_id,row.contested)!=(other.faction_id,other.contested):
                yield (rx+dx)*REGION_SIZE,(ry+dy)*REGION_SIZE,dx,dy


def _survey(pg,view,registry):
    """Keep every territory cell-exact, including partially known travel hexes."""
    tones = {region:paint(row) for region,row in view.influence.items()}
    water = {tid for tid,t in registry.terrains.items() if 'water' in t.tags}
    wash = pg.Surface((view.span,view.height),pg.SRCALPHA)
    regions = {}
    for x,y,tid in view.cells():
        region = region_coords(x,y)
        if tid in water or tid not in registry.terrains or region not in tones:
            continue
        wash.set_at((x-view.left,y-view.top),tones[region])
        regions[region] = view.influence[region]
    return wash,regions


def _hatching(pg,lines,view,regions,width):
    rect = lines.get_rect()
    # A split hex keeps both coats. Hatch only the contested portion.
    for (rx,ry),row in regions.items():
        if not row.contested and rect.w/view.span<2:
            continue
        left,top = rx*REGION_SIZE,ry*REGION_SIZE
        x,y = max(left,view.left),max(top,view.top)
        right = min(left+REGION_SIZE,view.left+view.span)
        bottom = min(top+REGION_SIZE,view.top+view.height)
        sx,sy = rect.w/view.span,rect.h/view.height
        lines.set_clip((round((x-view.left)*sx),round((y-view.top)*sy),
                        round((right-x)*sx),round((bottom-y)*sy)))
        tint = paint(row)
        for cell in in_bounds(x,y,right-x,bottom-y):
            points = _vertices(cell,view,rect)
            if rect.w/view.span>=2:
                # A thin inlay continues the travel grid through coloured land.
                pg.draw.lines(lines,(*DARK,72),True,points,3)
                pg.draw.lines(lines,(*tint,195),True,points,1)
            if row.contested:
                pg.draw.line(lines,(*CONTEST,218),points[1],points[4],max(1,width//2))
    lines.set_clip(None)


def _frontier(pg,lines,view,wash,regions,width):
    """Outline actual changes of control. Never project over fog or water."""
    sx,sy = lines.get_width()/view.span,lines.get_height()/view.height
    for x,y,dx,dy in _fronts(regions):
        a,b = x-view.left,y-view.top
        step,span = (b,view.height) if dx else (a,view.span)
        start = None
        last = min(span,step+REGION_SIZE)
        for i in range(max(0,step),last+1):
            u,v = (a,i) if dx else (i,b)
            # Both sides have to be surveyed dry land.
            if i<last and wash.get_at((u,v)).a and wash.get_at((u-dx,v-dy)).a:
                if start is None:
                    start = (round(u*sx),round(v*sy))
            elif start is not None:
                end = (round(u*sx),round(v*sy))
                pg.draw.line(lines,DARK,start,end,width+3)
                pg.draw.line(lines,OUTLINE,start,end,width)
                start = None


def draw(pg,canvas,view,registry):
    """Bake once per survey. Fog, unexplored holes and water stay untouched."""
    if not view.influence:
        return ()
    wash,regions = _survey(pg,view,registry)
    if not regions:
        return ()
    size = canvas.get_size()
    bounds = canvas.get_rect()
    layer = pg.transform.scale(wash,size)
    known = pg.mask.from_surface(layer)
    width = min(5,max(2,round(bounds.w/view.span)))
    # A full-colour rim around the known land follows even a narrow trail.
    core = known.copy()
    for step in ((width,0),(-width,0),(0,width),(0,-width)):
        core = core.overlap_mask(known,step)
    rim = known.copy()
    rim.erase(core,(0,0))
    edge = layer.copy()
    rim.to_surface(surface=edge,setcolor=None,unsetcolor=(0,0,0,0))
    layer.set_alpha(157)
    canvas.blit(layer,(0,0))
    inset = bounds.inflate(-width*2,-width*2)
    canvas.blit(edge,inset,inset)

    lines = pg.Surface(size,pg.SRCALPHA)
    _hatching(pg,lines,view,regions,width)
    _frontier(pg,lines,view,wash,regions,width)
    known.to_surface(surface=lines,setcolor=None,unsetcolor=(0,0,0,0))
    canvas.blit(lines,(0,0))
    return tuple(regions.values())


def badge(ui,center,tint,radius):
    """A point-up swatch repeats the silhouette of a travel hex."""
    x,y = center
    dx,dy = round(radius*.86),radius//2
    polygon = [(x,y-radius),(x+dx,y-dy),(x+dx,y+dy),
               (x,y+radius),(x-dx,y+dy),(x-dx,y-dy)]
    ui.pg.draw.polygon(ui.screen,tint,polygon)
    ui.pg.draw.lines(ui.screen,PANEL,True,polygon,1)


def legend(ui,state,rect):
    rows = state.claims_in_view
    entries = sorted({(row.label,paint(row)) for row in rows},
                     key=lambda entry:(entry[1]==WILD,entry[0]))
    if not entries:
        entries = [('No known claims',EDGE)]
    room = rect.width-109
    # Long names are also available in full in the pageable inspection panel.
    tight = sum(ui.font(14,True).size(label)[0]+40 for label,_ in entries)+12 > room
    size,gap = (13,28) if tight else (14,40)
    font = ui.font(size,True)
    visible = []
    used = 12
    for label,tint in entries:
        available = min(190,room-used-gap)
        if available<33:
            break
        text = ui.term._fit_ui_text(label,font,available)
        width = font.size(text)[0]+gap
        visible.append((text,tint,width))
        used += width
    if not visible:
        return
    box = ui.box((rect.right-used-14,rect.top+15,used,37),DARK,EDGE)
    x = box.x+7
    for label,tint,width in visible:
        badge(ui,(x+gap//3,box.centery),tint,8 if tight else 10)
        ui.label(label,(x+gap*3//4,box.centery),size,PANEL,True)
        x += width
