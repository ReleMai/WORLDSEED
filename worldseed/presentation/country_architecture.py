"""Agricultural and log-home carpentry in the shared exterior palette."""
from math import cos

from .civic_art import block, shade
from .shop_signs import INK

RED=(150,52,34)
CREAM=(235,207,157)
BROWN=(109,65,36)
GOLD=(218,153,55)


def barn_gate(pg,progress):
    """Outward swing of the two cross-braced leaves about the outer posts."""
    out=pg.Surface((136,120),pg.SRCALPHA)
    out.fill(INK)
    d=pg.draw
    for y in range(120):
        d.line(out,shade((32,23,23),round((y/120)**3*27)),(0,y),(135,y))
    for x in (0,68):
        panel=pg.Surface((68,120))
        panel.fill(INK)
        for i in range(6):
            block(pg,panel,(i*11+1,2,10,116),shade(RED,(i*17)%27-26))
        for j,k in ((6,111),(111,6)):
            d.line(panel,INK,(5,j),(62,k),8)
            d.line(panel,shade(CREAM,-43),(5,j),(62,k),5)
            d.line(panel,CREAM,(5,j-1),(62,k-1),2)
        for u in (1,59):
            block(pg,panel,(u,1,7,118),CREAM)
        for y in (2,109):
            block(pg,panel,(3,y,61,7),CREAM)
        for y in (13,99):
            d.rect(panel,INK,(0,y,23,5))
            for u in (4,18):
                d.circle(panel,GOLD,(u,y+2),1)
        d.circle(panel,INK,(58,62),6)
        d.circle(panel,GOLD,(58,62),4,2)
        w=round(68*cos(progress*1.43))
        panel=pg.transform.smoothscale(panel,(w,120))
        out.blit(pg.transform.flip(panel,bool(x),False),(136-w if x else 0,0))
    return out


def _hay(pg,s,x,y,width,height):
    d=pg.draw
    d.rect(s,INK,(x-1,y-1,width+2,height+2),border_radius=4)
    for i in range(height):
        c=shade(GOLD,21-i*71//height)
        d.line(s,c,(x,y+i),(x+width-1,y+i))
        for j in range(2):
            a=x+((i+29*j)*17)%(width-7)
            d.line(s,shade(c,45 if i%2 else -36),(a,y+i),(a+8,y+i-1))
    for u in (x+width//4,x+3*width//4):
        d.line(s,BROWN,(u,y),(u,y+height-1),3)
        d.line(s,CREAM,(u,y),(u,y+height-1))


def barn(pg,s,seed,doors,cols):
    w,h=s.get_size()
    d=pg.draw
    floor=h-4
    eave=h-91
    x=round((min(doors)+.5)*w/cols) if doors else w//2
    peak=max(6,eave-116)
    left=max(1,x-75)
    right=min(w-2,x+75)
    # Barn red vertical siding and lime-washed corner timbers.
    d.rect(s,INK,(0,eave,w,h-eave))
    for u in range(1,w-3,11):
        block(pg,s,(u,eave,10,84),shade(RED,(u*19+seed)%28-14))
        d.line(s,(110,43,32),(u+2,eave+6),(u+2,eave+80))
    for u in (1,w-9):
        block(pg,s,(u,eave,8,h-eave),CREAM)
    for y in (eave-4,floor-6):
        block(pg,s,(1,y,w-2,8),CREAM)
    for u in range(24,w-20,49):
        if abs(u-x)<63:
            continue
        d.rect(s,INK,(u-15,eave+16,31,25))
        for offset in (-9,0,9):
            d.rect(s,(210,131,59),(u+offset-3,eave+18,7,20))
        block(pg,s,(u-17,eave+40,35,4),CREAM)
        block(pg,s,(u-17,eave+13,35,4),CREAM)
    # Gambrel over the loft, carved beam tips, hoist hatch and an open sill.
    apex=(x,peak)
    shoulders=[(round(x+.7*(u-x)),peak+38) for u in (left,right)]
    points=[(left,eave+2),shoulders[0],apex,shoulders[1],(right,eave+2)]
    d.polygon(s,RED,points)
    for i in range(len(points)-1):
        a,b=points[i:i+2]
        d.line(s,INK,a,b,12)
        d.line(s,CREAM,a,b,7)
        d.line(s,(255,237,186),a,b,2)
    mid=(peak+eave)//2
    block(pg,s,(x-32,mid-18,64,eave-mid+18),CREAM)
    d.rect(s,INK,(x-25,mid-12,50,eave-mid+8))
    for side in (-1,1):
        d.line(s,CREAM,(x+side*33,eave-8),(x+side*48,mid+2),4)
    _hay(pg,s,x-20,eave-29,40,20)
    block(pg,s,(x-36,eave-8,72,7),BROWN)
    d.line(s,INK,(x,peak+6),(x,mid-14),5)
    d.circle(s,CREAM,(x,peak+18),5,2)
    if w-x>98:
        _hay(pg,s,w-56,floor-25,47,24)
        _hay(pg,s,w-52,floor-44,39,19)
    if x>100:
        _hay(pg,s,7,floor-25,44,24)


def log_siding(pg,s,eave,seed):
    w,h=s.get_size()
    base=shade(BROWN,seed%31)
    for v in range(eave,h-6,9):
        block(pg,s,(0,v,w,9),shade(base,(seed+v*7)%20-11))
        for x in (5,w-5):
            pg.draw.circle(s,INK,(x,v+4),5)
            pg.draw.circle(s,(187,126,69),(x,v+4),4)
            pg.draw.circle(s,BROWN,(x,v+4),2,1)
