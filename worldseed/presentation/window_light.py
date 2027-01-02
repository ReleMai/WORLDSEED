"""Cached emissive glass masks. Window coordinates follow the source art."""
from __future__ import annotations


def pane_material(materials, row, body):
    from .modular_facade import paint
    from .gpu_sun_shadows import _facade
    name, revision, _, w, h = body
    def mask():
        pg = materials.pg
        glass = pg.Surface((w,h), pg.SRCALPHA)
        paint(pg, row.shell, w, h, row.variant_id, windows=glass)
        return 'glass:'+name, revision, pg.image.tobytes(glass,'RGBA'), w, h
    return _facade(materials, row, materials._read(('glass',name,revision), mask))


def halo(pg, surface, x, y, w, h):
    # Low bloom across surrounding wood. Only the glass itself emits strongly.
    radius = max(1,round(max(w,h)*1.62))
    disc = pg.Surface((radius*2+1,)*2, pg.SRCALPHA)
    for r in range(radius, 0, -1):
        pg.draw.circle(disc, (255,255,255,round(112*(1-r/radius)**2)),
                       (radius,radius), r)
    # Keep a neighboring bloom from painting over a previously lit pane.
    surface.blit(disc, (x-radius,y-radius), special_flags=pg.BLEND_RGBA_MAX)


def _pane(pg, target, cx, cy, width, height):
    w, h = max(2,round(width)), max(3,round(height))
    x, y = round(cx), round(cy)
    halo(pg, target, x,y,w,h)
    box = pg.Rect(x-w//2,y-h//2,w,h)
    pg.draw.rect(target,(255,255,255,186),box,border_top_left_radius=w//3,
                 border_top_right_radius=w//3)
    if w >= 9:
        pg.draw.line(target,(0,0,0,24),(x,box.top),(x,box.bottom))
        pg.draw.line(target,(0,0,0,24),(box.left,y),(box.right,y))


# Centers and sizes on the six trimmed doorless residential atlas plates.
_DUNE = (
    (107,105, ((24,54,7,13),(35,54,7,13),(71,57,7,11),(87,57,7,11))),
    (99,106, ((71,17,5,15),(78,17,5,15),(85,17,5,15))),
    (96,95, ((48,33,15,9),)),
    (100,96, ((27,51,10,11),)),
    (100,108, ((15,44,7,12),(84,44,7,12))),
    (115,111, ((22,53,8,12),(39,53,8,12),(76,46,8,13),(93,46,8,13))),
)


# Inns and barracks can also have assigned residents.
_LODGING = {
    14: (126,84, ((23,40,7,12),(47,41,5,8),(61,41,5,8),(74,41,5,8),(101,40,7,12))),
    15: (123,93, ((15,40,6,9),(43,40,6,9),(77,40,6,9),(105,40,6,9))),
    28: (113,87, ((38,50,5,8),(54,50,5,8),(72,50,5,8))),
    29: (106,102, ((29,53,6,10),(52,53,6,10),(75,53,6,10))),
}


def dune_windows(pg,target,slot,cols):
    w,h = target.get_size()
    if cols == 1 or 3*w < h or 2*h < w:
        if h>84 and w>=28:
            _pane(pg,target,w//2,44,6,13)
    elif slot < len(_DUNE) or slot in _LODGING:
        sw,sh,panes = _DUNE[slot] if slot < len(_DUNE) else _LODGING[slot]
        for x,y,a,b in panes:
            _pane(pg,target,x*w/sw,y*h/sh,a*w/sw,b*h/sh)


def gable_windows(pg,target,style,eave,cols,doors,slot):
    w,h = target.get_size()
    if slot == 2:
        if style == 'pine_march':
            _pane(pg,target,w*.5,eave*.31,w*.048,eave*.108)
        else:
            for x in (.44,.56):
                _pane(pg,target,w*x,eave*.83,w*.042,eave*.117)
    elif slot == 1:
        if style == 'pine_march':
            _pane(pg,target,w*.5,eave*.72,w*.098,eave*.19)
        else:
            for x in (.36,.43,.50,.57):
                _pane(pg,target,w*x,eave*.62,w*.048,eave*.21)
    elif style == 'pine_march':
        _pane(pg,target,w*.50,eave*.69,w*.10,eave*.17)
        # The two end bays retain their shuttered windows below the gable.
        for column,fraction in ((0,.82),(cols-1,.30)):
            if column not in doors and (cols>1 or fraction==.30):
                _pane(pg,target,(column+fraction)*w/cols,eave+.35*(h-eave),
                      .30*w/cols,.19*(h-eave))
    else:
        for fraction in (.43,.48,.54,.59):
            _pane(pg,target,w*fraction,eave*.63,w*.033,eave*.20)


def window_ports(materials,row,panes,scale):
    """Locate the actual glass in each exposed bay, ignoring the diffuse halo."""
    if not row.outlets:
        return ()
    left,top,right,bottom = row.shell.bounds
    cols,rows = right-left+1,bottom-top+1
    w,h = panes.image_w,panes.image_h
    doors = {door.cell for door in row.doors}
    def centers():
        result = {}
        glass = materials.pg.image.frombytes(panes.rgba,(w,h),'RGBA')
        for rect in materials.pg.mask.from_surface(glass,128).get_bounding_rects():
            x = rect.centerx*cols/w
            y = rect.centery*rows/h
            result.setdefault(int(x),[]).append((y,x))
        return None,None,result
    data = materials._read(('glass-centers',panes.texture_id,panes.revision,cols,rows),centers)[2]
    beams = []
    for cell,mask in row.outlets:
        x,y,z = cell
        candidates = [(v,u) for v,u in data.get(x-left,()) if 0<y+1-top-v<2.5]
        if candidates and cell not in doors:
            bottom_y = max(candidates)[0]
            group = [u for v,u in candidates if bottom_y-v<.35]
            axis=mask>>25
            u,v=((sum(group)/len(group),y+1-top),(x-left,y+.5-top),
                 (x+.5-left,y-top),(x+1-left,y+.5-top))[axis]
            beams.append((scale*u,scale*v,scale,mask))
    return tuple(beams)
