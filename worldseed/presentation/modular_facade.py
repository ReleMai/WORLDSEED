"""Fit pitched roofs and framed shop fronts to exact public plan cells.

Every run of identical columns forms a separate wing. A convex corner can
therefore carry a lean-to, while holes keep their ground and remain empty.
"""
from hashlib import blake2b

from worldseed.systems.exterior_memory import shell_thresholds
from .character_attire import mix, ramp
from .civic_art import block, shade
from .portal_art import CANVAS, door_layout, leaf, portal_material
from .shop_signs import plaque, COLORS, INK
from .country_architecture import barn, log_siding
from .trade_roofs import fitting

WOOD = ramp((114,62,35))
STONE = (128,116,101)
SLATE = (76,98,111)
CLAY = (159,71,44)
REED = (174,126,62)
BARK = (126,86,56)
COPPER = (55,109,104)
ROOFS = {
    'shrine':COPPER,'archive':COPPER,'clinic':(107,68,74),'barracks':SLATE,
    'watchhouse':SLATE,'bakery':CLAY,'smithy':(82,80,84),'barn':REED,
    'market':(151,72,53),'inn':(118,52,45),'pottery':CLAY,'brewery':BARK,
    'weavery':(78,76,108),'fishery':(58,91,119),'mill':BARK,'outskirt_camp':REED,
    'armory':(77,88,96),'command_post':(131,63,48),'prison':(81,84,90),
    'treasury':(53,95,89),'mayoral_manor':(119,58,48),'meeting_hall':(119,77,55),
    'guardhouse':SLATE,'scout_lodge':(101,111,76),'stockade':(113,82,57),
}


def wings(shell):
    left,top,right,bottom = shell.bounds
    footprint = set(shell.footprint)
    active = {}
    for x in range(left,right+2):
        runs = []
        start = None
        for y in range(top,bottom+2):
            if (x,y) in footprint:
                if start is None:
                    start = y
            elif start is not None:
                runs.append((start,y))
                start = None
        for a,b in active.keys()-set(runs):
            yield active.pop((a,b)),a,x,b
        for run in runs:
            active.setdefault(run,x)


def _beam(pg,s,a,b,width=6):
    for off,c,w in ((0,INK,width+2),(0,WOOD[3],width),(-1,WOOD[4],1)):
        pg.draw.line(s,c,(a[0],a[1]+off),(b[0],b[1]+off),w)


def _window(pg,s,x,y,w,h,seed,windows=None):
    if windows is not None:
        from .window_light import halo
        halo(pg,windows,x,y+h//2,w,h)
    d=pg.draw
    d.rect(s,INK,(x-w//2-3,y-3,w+6,h+6),border_radius=3)
    block(pg,s,(x-w//2-2,y+1,w+4,h-2),WOOD[3])
    d.rect(s,INK,(x-w//2,y,w,h))
    pane_w=max(1,w//2-2)
    for i in range(2):
        for j in range(3):
            lit=(seed+i+j*2)%4!=0
            c=shade((219,137,61) if lit else (77,78,76),36-22*j)
            box=(x-w//2+i*w//2+1,y+1+j*h//3,pane_w,max(1,h//3-2))
            d.rect(s,c,box)
            if windows is not None:
                d.rect(windows,(255,255,255,(217 if lit else 145)-j*19),box)
            d.line(s,mix(c,(255,230,165),.5),box[:2],(box[0]+box[2]-1,box[1]))
    block(pg,s,(x-w//2-5,y+h+1,w+10,5),WOOD[3])


def _shingles(pg,s,rect,base,seed):
    """Alternating half-bond courses with self-shadow and narrow reed ties."""
    x,y,w,h=rect
    d=pg.draw
    s.set_clip(rect)
    reed=base==REED
    pitch=12 if reed else 9
    stride=6 if reed else 13
    d.rect(s,mix(base,INK,.67),rect)
    for row,v in enumerate(range(y,y+h,pitch)):
        for u in range(x-stride+(row%2)*stride//2,x+w,stride):
            n=(seed ^ u*317 ^ v*7919) % 23
            c=shade(base,n-5+round((.55-(v-y)/h)*27))
            d.rect(s,c,(u,v,stride-1,pitch-1),border_bottom_right_radius=2,border_bottom_left_radius=2)
            d.line(s,shade(c,-32),(u,v),(u+stride-2,v))
            d.line(s,shade(c,24),(u+1,v+pitch-2),(u+stride-3,v+pitch-2))
            if reed:
                d.line(s,shade(c,35),(u+2,v+3),(u+1,v+pitch-1))
                d.line(s,shade(c,-22),(u+4,v+2),(u+3,v+pitch-2))
            else:
                d.line(s,shade(c,12),(u+1,v+3),(u+stride//2,v+3))
                if n<4:
                    d.line(s,shade(c,-18),(u+7,v+1),(u+6,v+4))
    s.set_clip(None)


def _canopy(pg,s,x,y,width,tint):
    d=pg.draw
    for i in range(7):
        a=x-width//2+round(i*width/7)
        b=x-width//2+round((i+1)*width/7)
        color=tint if i%2==0 else (235,193,126)
        d.rect(s,INK,(a-1,y+2,b-a+2,19),border_bottom_left_radius=4,border_bottom_right_radius=4)
        d.rect(s,shade(color,-35),(a,y+2,b-a,17),border_bottom_left_radius=4,border_bottom_right_radius=4)
        d.rect(s,color,(a,y,b-a,13))
        d.line(s,shade(color,49),(a,y+12),(b-1,y+12))
        d.line(s,shade(color,-18),(a,y+2),(b-1,y+2))


def _wing(pg,w,h,cols,base,job,seed,doors,sign,windows=None):
    s=pg.Surface((w,h),pg.SRCALPHA)
    d=pg.draw
    if h<58 or w<28:
        _shingles(pg,s,(0,0,w,h),base,seed)
        return s
    if job in CANVAS:
        from .tent_art import pavilion
        return pavilion(pg,s,job,CANVAS[job],seed,doors,cols)
    masonry=job in ('smithy','watchhouse','barracks','mason_yard','shrine',
                    'guardhouse','prison','armory','treasury')
    plaster=(195,150,98) if seed%3 else (210,177,128)
    eave=max(30,h-min(93,round(.42*h)))
    if job=='log_cabin':
        eave=max(22,h-86)
    # Thick foundation and alternating plaster or rubble bays.
    d.rect(s,INK,(0,eave-4,w,h))
    for v in range(eave if masonry else h-19,h,10):
        for u in range(-8*(v//10%2),w,17):
            block(pg,s,(u,v,16,9),shade(STONE,(seed+u*23+v)%21-10))
    bay=w/cols
    if job in ('log_cabin','stockade'):
        log_siding(pg,s,eave,seed)
    elif not masonry:
        for v in range(eave,h-19):
            c=shade(plaster,-max(0,48-(v-eave)*2)-(v%9==0)*5)
            d.line(s,c,(3,v),(w-4,v))
    for i in range(cols+1):
        x=min(w-4,max(3,round(bay*i)))
        block(pg,s,(x-3,eave,7,h-eave-4),WOOD[3])
        if i==cols:
            continue
        center=round((i+.5)*bay)
        end=round((i+1)*bay)-3
        if h-eave>56:
            _beam(pg,s,(x,eave+27),(center,eave+5),4)
            _beam(pg,s,(end,eave+27),(center,eave+5),4)
        if i in doors or h-eave<40:
            continue
        if sign==i:
            size=min(52,h-eave-11,round(bay)-2)
            s.blit(pg.transform.smoothscale(plaque(pg,job),(size,size+5)),(center-size//2,eave+5))
        else:
            win_y=eave+round((h-eave)*.32)
            if job in ('prison','stockade'):
                block(pg,s,(center-13,win_y-2,26,29),WOOD[2])
                d.rect(s,INK,(center-10,win_y,20,23))
                for tx in range(center-7,center+10,5):
                    d.line(s,SLATE,(tx,win_y),(tx,win_y+22),3)
                    d.line(s,(153,152,136),(tx-1,win_y),(tx-1,win_y+21))
                block(pg,s,(center-15,win_y+23,30,5),STONE)
            else:
                _window(pg,s,center,win_y,min(20,round(bay*.46)),min(29,(h-eave)//3),seed+i,windows)
            if job in ('market','inn','bakery','weavery','butcher','fishery') and h-eave>60:
                _canopy(pg,s,center,win_y-14,round(bay)-6,COLORS[job])
            elif job=='residence' and h-eave>75 and i%2==seed%2:
                for k in range(12):
                    a=center-10+(k*7)%22
                    b=h-26+(seed+k*3)%7
                    d.circle(s,(74,91,43),(a,b),4)
                    d.circle(s,(246,148,74) if k%2 else (188,57,36),(a,b-2),2)
                block(pg,s,(center-13,h-20,26,7),WOOD[3])

    # Sloping hips leave the top corners transparent. All overhangs stay on
    # the admitted module, including roofs that face into a courtyard.
    peak=max(4,min(21,eave//6))
    inset=min(32,w//5)
    _shingles(pg,s,(0,peak,w,eave-peak),base,seed)
    for a,b in ((0,inset),(w-1,w-inset-1)):
        d.polygon(s,(0,0,0,0),[(a,peak),(b,peak),(a,eave-5)])
        _beam(pg,s,(a,eave-2),(b,peak),5)
    for i in range(inset-4,w-inset,16):
        block(pg,s,(i,peak-4,min(16,w-inset+4-i),8),shade(base,28))
    block(pg,s,(0,eave-3,w,7),WOOD[2])
    d.line(s,shade(base,46),(1,eave-3),(w-2,eave-3))
    for x in range(5,w,22):
        block(pg,s,(x,eave,6,8),WOOD[3])
    if job=='barn' and w>=128 and h>=182:
        barn(pg,s,seed,doors,cols)
        return s
    if w<80 or eave<52:
        return s

    # Brick stacks and inset gables break up wide roof planes.
    stack=w-inset-14 if seed%2 else inset+14
    if job not in ('market','barn','outskirt_camp','shrine'):
        d.rect(s,INK,(stack-11,4,22,peak+24))
        for v in range(5,peak+26,6):
            for u in (-10,0):
                block(pg,s,(stack+u,v,9,5),shade((149,85,57),(seed+u+v)%30))
        block(pg,s,(stack-13,2,26,8),STONE)
        d.rect(s,INK,(stack-9,2,18,3))
    for x in range(w//2 if w<220 else 64,w-34,96):
        if abs(stack-x)<31 or eave<88:
            continue
        if job in ('mill','shrine','smithy','pottery') and abs(x-w//2)<56:
            continue
        y=round(eave*.53)
        d.polygon(s,INK,[(x-22,y),(x,y-21),(x+22,y),(x+21,y+30),(x-21,y+30)])
        d.polygon(s,plaster,[(x-18,y),(x,y-16),(x+18,y),(x+18,y+26),(x-18,y+26)])
        _window(pg,s,x,y,18,23,seed+x,windows)
        for k in (-1,1):
            _beam(pg,s,(x+25*k,y+3),(x,y-20))
        d.circle(s,(245,182,99),(x,y-10),2)
    fitting(pg,s,job,eave)
    return s


def paint(pg,shell,width,height,variant_id='',*,windows=None):
    """Generate only from stable public geometry and variant identity."""
    root=pg.Surface((width,height),pg.SRCALPHA)
    left,top,right,bottom=shell.bounds
    identity=f'facade:{shell.uid}:{variant_id}:{shell.building_form}'
    seed=int.from_bytes(blake2b(identity.encode(),digest_size=4).digest(),'big')
    job='log_cabin' if shell.building_form.startswith('log_cabin_') else shell.function
    base=ROOFS.get(job,(CLAY,SLATE,REED,BARK)[seed%4])
    for name,color in [('thatch',REED),('reed',REED),('slate',SLATE),('tile',CLAY)]:
        if name in variant_id:
            base=color
    if job=='log_cabin':
        # Blueprint selection, rather than construction order, sets the
        # visible wood and roofing of each cabin.
        seed=int.from_bytes(blake2b(shell.building_form.encode(),digest_size=4).digest(),'big')
        base=(REED,BARK,SLATE,CLAY,COPPER)[seed%5]
    dx,dy=width/(right-left+1),height/(bottom-top+1)
    points=dict(shell_thresholds(shell))
    needs_sign=job not in ('residence','house','outskirt_camp','cottage','log_cabin')
    sections=wings(shell)
    if job=='log_cabin' and len(shell.footprint)>9:
        sections=[(x,y,x+3,y+3) for x,y in shell.footprint
                  if (x-left)%3==0 and (y-top)%3==0]
    # Paint the main elevation last so its towers, signs and roof edges
    # occlude the attached lower returns. Select the sign bay on it first.
    elevations = sorted(sections,key=lambda r:(r[0]-r[2],-r[3],r))
    layers = []
    for x,y,u,v in elevations:
        x0,y0=round((x-left)*dx),round((y-top)*dy)
        w=round((u-left)*dx)-x0
        h=round((v-top)*dy)-y0
        occupied={a-x for a,b in points if x<=a<u and b==v-1}
        free=[i for i in range(u-x) if i not in occupied]
        sign=None
        if needs_sign and free and w>=32 and h>=120:
            mark=shell.entrance[0]-x if shell.entrance else (u-x)//2
            sign=min(free,key=lambda i:abs(i-mark))
            needs_sign=False
        if job=='log_cabin' and (x,y-1) in shell.footprint:
            # A shared valley joins the next bay beneath its sloping hips.
            _shingles(pg,root,(x0,y0,w,max(2,h//2)),shade(base,-26),seed)
        from .regional_art import wing
        glass = windows.subsurface((x0,y0,w,h)) if windows is not None else None
        regional = wing(pg, variant_id.partition("|")[0], job, (w,h), u-x, occupied, sign,
                        uid=shell.uid, windows=glass)
        image=regional or _wing(pg,w,h,u-x,base,job,seed+x+y,occupied,sign,glass)
        if regional and u-x==1 and not occupied:
            # Continue actual siding into the shared joint, beneath the main
            # elevation. A solid filler block used to cover windows and signs.
            for side in (-1,1):
                for cy in range(y,v):
                    if (x+side,cy) not in shell.footprint:
                        continue
                    start=max(height//2,round((cy-top)*dy))
                    end=round((cy+1-top)*dy)
                    if end <= start or w < 4:
                        continue
                    strip = image.subsurface((w//2,start-y0,2,end-start))
                    offset = x0-w//2 if side<0 else x0+w
                    root.blit(pg.transform.scale(strip,(w//2,end-start)),(offset,start))
        layers.append((image,(x0,y0)))
    for image,pos in reversed(layers):
        root.blit(image,pos)

    # An unobserved threshold has a neutral facade. Only an admitted door
    # command overlays the current (or remembered) state of the physical leaf.
    for point in points:
        x,y,w,h=(round(f*m) for f,m in zip(door_layout(shell,point),(width,height,width,height)))
        if w<1 or h<1:
            continue
        material = portal_material(shell, point)
        if '-' in material:
            root.blit(pg.transform.smoothscale(leaf(pg,material,0),(w,h)),(x,y))
            continue
        if material.startswith('canvas_'):
            for edge in (x-3,x+w):
                block(pg,root,(edge,y-6,4,h+8),WOOD[3])
                for rise in (3,6,h-8):
                    block(pg,root,(edge-1,y+rise,6,2),REED)
            block(pg,root,(x-6,y-4,w+12,5),WOOD[3])
            root.blit(pg.transform.smoothscale(leaf(pg,material,0),(w,h)),(x,y))
            continue
        block(pg,root,(x-3,y-3,w+6,h+5),WOOD[2])
        block(pg,root,(x-4,y-5,w+8,6),WOOD[4])
        root.blit(pg.transform.smoothscale(leaf(pg,material,0),(w,h)),(x,y))
        block(pg,root,(x-3,y+h,w+6,3),STONE)
    return root
