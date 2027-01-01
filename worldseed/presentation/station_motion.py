"""Art-only cycles for visible, working fixtures and fire beds."""
from dataclasses import replace
from math import sin, cos, tau

from worldseed.systems.hearth import CAPACITY, EMBERS, STATIONS
from worldseed.systems.state import pos_key
from worldseed.systems.workshops import WORKSHOP_PROFILES, STATION_PIECE_ALIASES, station_type

_SURFACES = {
    'plane': ('workbench',), 'saw': ('workbench',), 'weave': ('loom',), 'sew': ('loom',),
    'grind': ('millstone','herbalist_table'), 'smelt': ('forge',), 'brew': ('brewery_vat',),
    'cut': ('butcher_table','masonry_bench'), 'tan': ('tanning_frame',),
    'cook': ('campfire','stone_hearth','bakery_oven','smoke_rack'), 'craft': (),
}
_VALID = set(WORKSHOP_PROFILES) | STATIONS | {'core:drying_rack'}


def capture_stations(snapshot,current,viewer,state,commands):
    """Match one nearby visible fixture per working actor, never a scheduled shift."""
    inside = getattr(snapshot,'interior_scene',None)
    jobs = {j.station_key for j in getattr(state,'processing_jobs',{}).values()
            if j.status=='working' and j.complete_minute>snapshot.minute}
    fixtures = {}
    wildfire = {f.cell for f in getattr(snapshot,'fires',()) if not (f.structure or f.dawn_burn)}
    for obj in getattr(inside or snapshot,'objects',()):
        kind = station_type(STATION_PIECE_ALIASES.get(obj.content_id,obj.content_id))
        if kind=='core:camp_bonfire':
            kind='core:campfire'
        if kind not in _VALID:
            continue
        if inside:
            a,b,c,d = obj.bounds
            fixtures['interior:'+obj.uid] = kind, (a+c)/2,(b+d)/2, None,False
        elif obj.foot.cell in snapshot.current_cells:
            x,y,z = obj.foot.cell
            fuel = getattr(obj,'fuel',None)
            if obj.content_id=='core:camp_bonfire':
                fuel=CAPACITY
            if getattr(obj,'wet',False) or (kind in STATIONS and obj.foot.cell in wildfire):
                fuel = -EMBERS
            fixtures['object:'+obj.uid] = kind,x+.5,y+.5,fuel,pos_key(x,y,z) in jobs
    for fire in getattr(snapshot,'fires',()):
        if not (fire.structure or fire.dawn_burn) and fire.fuel is not None:
            x,y,z = fire.cell
            fixtures[f'fire:{z}:{x}:{y}'] = 'core:campfire',x+.5,y+.5,fire.fuel,False
    if not fixtures:
        return {}
    active = {key for key,row in fixtures.items() if row[4]}
    nearest = {}
    for uid,(foot,look) in current.items():
        if uid!=viewer:
            allowed = _SURFACES.get(look.pose.action) if look else None
            if allowed is None:
                continue
        best = {}
        for key,(kind,x,y,fuel,working) in fixtures.items():
            distance = (foot.x-x)**2+(foot.y-y)**2
            if distance>8.01 or (uid!=viewer and allowed and kind[5:] not in allowed):
                continue
            if kind not in best or distance<best[kind][0]:
                best[kind] = distance,key
        if uid==viewer:
            nearest = {key for distance,key in best.values()}
        elif best:
            active.add(min(best.values())[1])
    indices = {}
    for i,cmd in enumerate(commands):
        key = cmd.visual_id
        if key not in fixtures or cmd.remembered:
            continue
        kind,x,y,fuel,_ = fixtures[key]
        natural = key.startswith('fire:')
        level = None
        if fuel is not None:
            capacity = 80 if natural else CAPACITY
            level = (-1 if fuel<=-EMBERS else 0 if fuel<=0
                     else min(4,1+(fuel*4-1)//capacity))
        indices[i] = kind,level,key in active,key in nearest,natural,(int(x*7+y*3)%16)
    return indices


def animated(materials,cmd,info,now,station):
    kind,level,working,near,natural,offset = info
    working |= near and station==kind
    if level is None and not working:
        return cmd
    if level is None and kind in STATIONS:
        level = 3
    if level == -1:
        working = False
    step = 0 if level==-1 else (int(now*13)+offset)%16
    key = f'cycle:{cmd.texture_id}:{kind}:{level}:{int(working)}:{int(natural)}:{step}'
    def paint():
        pg = materials.pg
        if kind=='core:campfire' and level is not None and not cmd.visual_id.startswith('interior:'):
            from .weather_art import cold_station
            art = pg.Surface((48,48),pg.SRCALPHA) if natural else cold_station(pg,kind)
        else:
            art = pg.image.frombytes(cmd.rgba,(cmd.image_w,cmd.image_h),'RGBA')
            if min(art.get_size())<48 or max(art.get_size())>128:
                art = pg.transform.scale(art,(72,72))
        if level is not None:
            _fire(pg,art,kind,level,step,natural)
        if working:
            _work(pg,art,kind[5:],step)
        return key,cmd.revision,pg.image.tobytes(art,'RGBA'),*art.get_size()
    tex,rev,rgba,w,h = materials._read((key,cmd.revision),paint)
    return replace(cmd,texture_id=tex,rgba=rgba,image_w=w,image_h=h)


def _fire(pg,art,kind,level,step,natural):
    w,h = art.get_size()
    pit = kind=='core:campfire'
    if not pit:
        # Cool incandescent pixels without replacing a forge with a fire ring.
        for y in range(h):
            for x in range(w):
                r,g,b,a = art.get_at((x,y))
                if a and r>190 and g<.88*r and b<.47*r:
                    art.set_at((x,y),(94,70,56,a))
    if level<0:
        return
    fire = pg.Surface((48,48),pg.SRCALPHA)
    t = tau*step/16
    base = 41 if natural else 34 if pit else 35 if kind=='core:bakery_oven' else 31
    for k in range(7):
        x = 17+k*2
        pg.draw.ellipse(fire,(204+round(43*sin(t+k)),59,14),(x,base-k%3,4,2))
    if level:
        for i in range(-2,3):
            sway = sin(t*2+i*2)+sin(t*3+i)
            height = (7+level*4)*(1-.21*abs(i))*(1+.16*sway)*(1 if pit else .56)
            x = 24+i*(4 if pit else 3)
            y = base-abs(i)
            for scale,color in ((1.,(237,63,14)),(.82,(255,148,18)),(.56,(255,220,64)),(.30,(255,248,178))):
                r = max(1,round((3+level*.49)*scale))
                length = round(height*scale)
                tip = round(sway*1.7*scale)
                pg.draw.polygon(fire,color,((x-r,y-1),(x-r+1,y-length//2),
                    (x+tip,y-length),(x+r,y-length//3),(x+r-1,y),(x,y+1)))
    for i in range(4):
        f = ((step+i*4)%16)/16
        x = 24+round(7*sin(i*5+f*3)+5*f)
        y = base-round((level*3 if level else 3)+f*18)
        if level:
            pg.draw.line(fire,(255,194,76,round(255*(1-f))),(x,y),(x,y+1))
        else:
            pg.draw.circle(fire,(174,162,157,round(132*(1-f))),(x,y),round(1+4*f))
    art.blit(pg.transform.scale(fire,(w,h)),(0,0))


def _work(pg,art,kind,step):
    layer = pg.Surface((48,48),pg.SRCALPHA)
    t = tau*step/16
    draw = pg.draw
    if kind=='loom':
        x = round(23+11*cos(t))
        for k in range(14,36,3):
            draw.line(layer,(221,181,122) if k%2 else (146,90,63),(k,15),(k,30+round(sin(t+k))))
        draw.line(layer,(130,49,37),(12,27),(35,27),3)
        draw.polygon(layer,(251,209,112),((x-5,23),(x,21),(x+5,23),(x,25)))
    elif kind in ('millstone','pottery_wheel'):
        x,y = round(24+10*cos(t)),round(24+4*sin(t))
        draw.ellipse(layer,(84,79,74),(10,18,28,12))
        draw.ellipse(layer,(174,155,125),(11,17,26,11))
        draw.line(layer,(85,75,59),(24,23),(x,y),2)
        draw.line(layer,(77,45,26),(x,y),(x,y-7),4)
        draw.line(layer,(222,173,104),(x-1,y-2),(x-1,y-7),2)
    elif kind in ('drying_rack','tanning_frame'):
        for x in range(15,35,6):
            end = x+round(3*sin(t+x))
            draw.polygon(layer,(190,123,73),((x,15),(x+4,15),(end+4,30),(end,32)))
    else:
        vapor = kind in ('brewery_vat','smoke_rack','bakery_oven','campfire','stone_hearth')
        color = {'forge':(255,149,32),'masonry_bench':(214,209,202),
                 'herbalist_table':(150,197,81),'butcher_table':(213,111,68)}.get(kind,(244,202,130))
        for k in range(7):
            f = ((step+k*5)%16)/16
            x = 24+round((k-3)*(1+f*4))
            y = 22-round(18*f) if vapor else 24-round(11*sin(f*3.6))
            if vapor:
                draw.circle(layer,(247,230,199,round(160*(1-f))),(x,y),round(1+f*3))
            else:
                draw.line(layer,color,(x,y),(x+1,y-1 if k%2 else y+1),2)
    art.blit(pg.transform.scale(layer,art.get_size()),(0,0))
