"""Fitted exterior thresholds. Backgrounds never contain private room pixels."""
from dataclasses import replace
from functools import lru_cache
from math import cos

from .character_attire import mix, ramp

INK = (34,22,25)
BRONZE = ((112,61,29),(185,118,49),(250,206,119))
PALETTES = {'oak':(144,71,32),'iron':(85,93,94),'pine':(55,92,78),'lacquer':(123,44,34)}
FRAMES = 8
SWING_SECONDS = .34


def material_for(function):
    if function=='barn':
        return 'barn'
    if function in ('watchtower','watchhouse','barracks','fortress','smithy','guardhouse'):
        return 'iron'
    if function in ('market','clinic','weavery','fishery'):
        return 'pine'
    if function in ('shrine','archive','inn','brewery','school'):
        return 'lacquer'
    return 'oak'


def door_layout(shell, point):
    """Normalized leaf rectangle. A side door stays in its threshold cell."""
    if point is None:
        return (0.,0.,0.,0.)
    x,y = point
    left,top,right,bottom = shell.bounds
    w,h = right-left+1,bottom-top+1
    side=shell.door_side_at(point)
    if shell.building_form.startswith('log_cabin_'):
        side=('south','west','north','east')[shell.orientation%4]
    upright = side=='south' and (x,y-1) in shell.footprint
    width,height = (.76,1.55) if upright else (.72,.89)
    if upright and shell.function=='barn' and all((x+i,y-j) in shell.footprint
                                                 for i in (-1,1) for j in (0,1)):
        width,height=1.84,1.62
    return ((x-left+(.5-width/2))/w, (y-top+.94-height)/h, width/w, height/h)


@lru_cache(maxsize=48)
def leaf(pg,material,frame):
    """Swing the planked face on its hinge, leaving the jamb at full width."""
    if material=='barn':
        from .country_architecture import barn_gate
        return barn_gate(pg,frame/FRAMES)
    out=pg.Surface((64,120),pg.SRCALPHA)
    d=pg.draw
    out.fill((30,20,24))
    p=ramp(PALETTES[material])
    for y in range(120):
        d.line(out,mix((30,20,24),(80,51,35),(y/120)**4),(0,y),(63,y))
    for y in (64,88,104,115):
        d.line(out,(48,29,25),(0,y),(63,y))
    for x in (3,60):
        d.line(out,(79,45,30),(x,0),(x,119),5)
    fraction=frame/FRAMES
    width=round(58*cos(fraction*1.39))
    def pos(u,v):
        return round(3+width*u/58),round(v*(1-fraction*u/345)+fraction*u*.15)
    def poly(color,*pts):
        d.polygon(out,color,[pos(*point) for point in pts])
    def line(color,*pts,w=1):
        d.lines(out,color,False,[pos(*point) for point in pts],w)
    for i in range(6):
        x=i*10
        poly(p[2+i%2],(x,0),(x+9,0),(x+9,116),(x,116))
        line(p[4],(x+1,0),(x+1,113),w=2)
        line(INK,(x,0),(x,116))
        for j in range(6):
            y=(j*29+i*7)%98
            a=x+2+(j*3+i)%6
            line(p[3 if j%2 else 2],(a,y),(a-1,y+6),(a,y+14))
    for y in (10,35,92,110):
        poly(INK,(1,y-4),(48,y-3),(54,y),(48,y+3),(1,y+4))
        line((113,104,87),(2,y-2),(46,y-2))
        for x in (5,19,43):
            d.circle(out,BRONZE[1],pos(x,y),2)
    line(INK,(2,94),(53,37),w=7)
    line(p[3],(2,94),(53,37),w=5)
    line(p[4],(2,93),(53,36))
    if not frame:
        d.polygon(out,INK,((44,46),(52,55),(50,70),(39,70),(37,55)))
    x,y=pos(45,59)
    d.circle(out,INK,(x,y+6),7,3)
    d.circle(out,BRONZE[1],(x,y+5),6,2)
    d.circle(out,BRONZE[2],(x,y),3)
    if frame:
        line(BRONZE[0],(58,1),(58,117),w=4)
        line(BRONZE[1],(57,1),(57,116))
    for y in range(24):
        out.fill((119+5*y,119+5*y,119+5*y,255),(0,y,64,1),special_flags=pg.BLEND_RGBA_MULT)
    return out


def door_source(materials,material,frame):
    def load():
        surface=leaf(materials.pg,material,frame)
        return (f'gpu:building-door:{material}:{frame}',3,materials.pg.image.tobytes(surface,'RGBA'),*surface.get_size())
    return materials._read(('portal',material,frame),load)


class DoorSwings:
    """Transitions only for continuously observed leaves, never memory rows."""

    def __init__(self):
        self.tracks={}

    @staticmethod
    def phase(track,now):
        _,start,goal,at=track
        t=min(1.,max(0.,(now-at)/SWING_SECONDS))
        return start+(goal-start)*t*t*(3-2*t)

    def observe(self,commands,now):
        seen={}
        for draw in commands:
            if (draw.remembered or not draw.visual_id.startswith('building-door:')
                    or not draw.texture_id.startswith('gpu:building-door:')):
                continue
            _,material,number=draw.texture_id.rsplit(':',2)
            uid=draw.visual_id
            goal=int(number)
            old=self.tracks.get(uid)
            if not old or old[0]!=material:
                seen[uid]=(material,goal,goal,now)
            elif old[2]!=goal:
                seen[uid]=(material,self.phase(old,now),goal,now)
            else:
                seen[uid]=old
        self.tracks=seen

    def animated(self,draw,now,materials):
        track=self.tracks.get(draw.visual_id)
        if not track or track[1]==track[2] or now-track[3]>=SWING_SECONDS:
            return draw
        key,revision,rgba,w,h=door_source(materials,track[0],round(self.phase(track,now)))
        return replace(draw,texture_id=key,revision=revision,rgba=rgba,image_w=w,image_h=h)
