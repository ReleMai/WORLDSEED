"""Small, layered refractory hearth. Only flame and reflection phases use wall time."""
from functools import lru_cache
from math import cos, pi, sin, sqrt

from worldseed.systems.smelting import SCRAPS_PER_PORTION


def tint(color, gain):
    return tuple(min(255,max(0,int(v*gain))) for v in color)


@lru_cache(maxsize=1)
def masonry(pg):
    s = pg.Surface((240,114))
    d = pg.draw
    s.fill((30,21,21))
    for row in range(11):
        for col in range(11):
            x,y = 26*col-13*(row%2),row*11
            gain = .65+((row*13+col*7)%17)/40
            d.rect(s,tint((91,59,46),gain),(x,y,25,10),border_radius=2)
            d.line(s,tint((138,94,69),gain),(x+1,y),(x+23,y))
            d.line(s,tint((55,38,36),gain),(x+2,y+9),(x+22,y+9))
            for n in range(13):
                s.set_at((x+(n*9+col)%23+1,y+1+(row*4+n*3)%8),tint((71,49,43),gain))
    # A radial arch with individual wedge stones, lighter along the firebox.
    d.circle(s,(24,16,19),(120,94),95)
    d.circle(s,(48,25,24),(120,94),76)
    for i in range(17):
        def corner(radius,offset):
            a = pi*(i+offset)/17
            return 120-round(radius*cos(a)),94-round(radius*sin(a))
        gain = .74+(i*11%17)/38
        outer = 96 if i==8 else 93
        d.polygon(s,tint((105,72,56),gain),
                  [corner(outer,.06),corner(outer,.94),corner(76,.94),corner(76,.06)])
        for radius,color in ((outer,(176,128,93)),(outer-3,(132,89,65)),
                             (79,(144,81,51)),(76,(226,118,59))):
            d.line(s,tint(color,gain),corner(radius,.08),corner(radius,.92))
        d.line(s,(60,39,33),corner(outer,.94),corner(76,.94))
    for x in (10,216):
        d.rect(s,(28,22,25),(x,0,14,114))
        d.line(s,(93,75,60),(x+1,0),(x+1,111))
        for y in range(9,105,26):
            d.circle(s,(76,67,57),(x+7,y),3)
            d.line(s,(181,132,85),(x+5,y-2),(x+8,y-2))
    d.rect(s,(49,29,24),(30,94,180,17))
    for i in range(5):
        d.rect(s,(53,41,36),(i*48,106,47,9))
        d.line(s,(133,86,54),(i*48,106),(i*48+46,106))
    return s


@lru_cache(maxsize=12)
def glow(pg, level):
    s = pg.Surface((240,114))
    for r in range(108,0,-2):
        gain = (1-r/108)**2*(.18+.14*level)
        pg.draw.ellipse(s,tint((248,85,15),gain),(120-r,87-int(r*.75),2*r,int(r*1.5)))
    return s


@lru_cache(maxsize=12)
def crucible(pg, level):
    s = pg.Surface((240,114),pg.SRCALPHA)
    d = pg.draw
    # Oval sections narrow towards the foot. Hot chamotte reflects the coals.
    for y in range(47,99):
        height = (y-47)/52
        half = round(43-6*height-10*height**4)
        for dx in range(-half,half+1):
            nx = dx/half
            nz = sqrt(1-nx*nx)
            grain = ((y*373+dx*277 ^ dx*dx*23+y*y*89)%17)-8
            depth = y+round(9*nz)
            key = .31+.52*max(0,.65*nz-.9*nx)+.45*abs(nx)**4
            lift = (height**2+.63*abs(nx)**4)*(.16+.071*level)
            s.set_at((120+dx,depth),tuple(min(255,max(0,round(c*key+grain+e*lift)))
                        for c,e in zip((115,88,68),(248,80,20))))
    for y,w,h,color in ((49,46,13,(46,30,24)),(47,46,12,(142,98,67)),
                        (46,46,12,(206,152,104)),(46,42,10,(76,45,32)),(47,40,9,(36,25,24))):
        d.ellipse(s,color,(120-w,y-h,2*w,2*h))
    d.polygon(s,(178,120,79),[(154,39),(174,40),(161,49),(154,47)])
    d.line(s,(255,203,139),(154,39),(173,40))
    d.polygon(s,(63,40,30),[(154,41),(169,41),(157,46)])
    for i in range(15):
        x=82+i*5
        d.line(s,(113,74,51),(x,56-int((x-120)**2*.005)),(x+1,56-int((x-120)**2*.005)))
    return s


def hearth(bench, charge, phase):
    pg = bench.pg
    level = min(11,round(10*charge.heat/max(1,charge.target))) if bench.samples else 0
    from .smith_art import scene
    s = scene(pg,"smelt").copy()
    d = pg.draw
    if bench.firing:
        s.blit(glow(pg,level),(0,0),special_flags=pg.BLEND_RGB_ADD)
    for i in range(68 if bench.firing else 0):
        x,y = (i*67)%168+36,(i*5)%11+94
        ember = .52+.28*sin(i+phase*5)+level*.04
        d.ellipse(s,tint((248,83,21),ember),(x,y-3,10,6))
        d.ellipse(s,(56,30,25),(x+1,y-4,7,5))
    for i in range(21 if bench.firing else 0):
        x = 48+i*7
        z = sin(i*8+phase*8)
        length = round((6+level*4)*(.7+.3*z))
        for width,h,color in ((9,1,(166,47,14)),(6,.78,(240,92,24)),(3,.42,(255,203,82))):
            tip = (x+round(6*z),96-round(length*h))
            d.polygon(s,color,[(x-width,97),(x-width//2,97-round(length*h*.54)),
                               tip,(x+width,97)])
        if level:
            age = (phase*(.58+i%4*.15)+i*.43)%1
            spark = (x+round(5*sin(i+age*4)),round(92-age*64))
            d.line(s,tint((255,207,78),1-age*.4),spark,(spark[0]+1,spark[1]-2))
    if bench.firing:
        s.blit(scene(pg,"flameFX",(57,57),int(phase*10)),(140,48))
    s.blit(crucible(pg,level),(0,0))
    frame = min(6,int((phase-bench.pumped)*13))
    s.blit(scene(pg,"squeeze",(75,75),frame),(0,36))
    d.rect(s,(26,20,18),(96,0,48,21))
    for x in range(100,142,6):
        d.line(s,(176,85,36),(x,2),(x,18),2)
    end = 3 if bench.vent else 21
    d.polygon(s,(87,76,69),[(96,1),(144,1),(145,end),(95,end)])
    if not bench.vent:
        for i in range(5):
            d.line(s,(75+4*i,66+3*i,59+3*i),(97,2+i*4),(143,2+i*4),3)
        for x in (99,141):
            for y in (4,16):
                d.circle(s,(206,148,92),(x,y),1)
        d.rect(s,(54,44,37),(110,8,20,5),border_radius=2)
        d.line(s,(194,127,77),(111,9),(128,9))
    d.line(s,(208,143,87),(95,end),(145,end),2)
    d.circle(s,(191,124,60),(120,end),2)
    if bench.firing and charge.molten:
        for i in range(7):
            d.ellipse(s,tint((255,173,53),.68+i*.088),(81+i,40+i,78-2*i,15-2*i))
        for i in range(9):
            x = 118+round(26*cos(phase*1.7+i*3.7))
            y = 47+round(4*sin(phase*2.5+i*5))
            d.line(s,(255,244,185),(x,y),(x+i%4+1,y))
    else:
        chunks = [i for i,n in enumerate(bench.quantities[:5]) for _ in range(n)]
        if len(bench.quantities)>7:
            chunks.extend(7 for _ in range(0,bench.quantities[7],SCRAPS_PER_PORTION))
        for i,n in enumerate(chunks):
            size = max(10,23-len(chunks)-level)
            chunk = pg.transform.scale(bench.sprite(n),(size,size))
            x = 120+round((i-(len(chunks)-1)*.5)*min(16,58/max(1,len(chunks)-1)))
            s.blit(chunk,chunk.get_rect(center=(x,45-3*(i%2))))
        for i,n in enumerate(bench.quantities[5:7]):
            if n:
                fuel = pg.transform.scale(bench.sprite(5+i),(15,15))
                for j in range(min(5,n)):
                    x = 42+j*6 if i==0 else 182-j*6
                    s.blit(fuel,(x,89-2*(j%2)))
    if bench.firing:
        from worldseed.presentation.workshop_smoke import panel
        panel(pg,s,65,74,72,phase)
        panel(pg,s,168,72,72,phase+1.35)
    return pg.transform.scale(s,(480,228))
