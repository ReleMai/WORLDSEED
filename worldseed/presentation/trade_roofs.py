"""Specialized roof fittings for public buildings."""
from .civic_art import block
from .shop_signs import INK, GOLD, LIGHT

OAK=(108,58,32)
BRONZE=(182,117,51)


def _bell(pg,s,x,h):
    d=pg.draw
    d.rect(s,INK,(x-29,34,58,h-35))
    for a in (x-27,x+17):
        block(pg,s,(a,31,10,h-34),(178,149,103))
    for y in (36,h-10):
        block(pg,s,(x-31,y,62,9),OAK)
    d.polygon(s,INK,[(x-36,38),(x,4),(x+36,38)])
    d.polygon(s,(92,149,133),[(x-31,36),(x,8),(x,35)])
    d.polygon(s,(36,85,85),[(x+31,36),(x,8),(x,35)])
    d.circle(s,GOLD,(x,7),5)
    d.circle(s,LIGHT,(x-1,6),2)
    y=(h+34)//2
    d.line(s,BRONZE,(x,45),(x,y),4)
    d.circle(s,GOLD,(x,y),11)
    d.polygon(s,GOLD,[(x-10,y),(x+10,y),(x+14,y+12),(x-14,y+12)])
    d.circle(s,BRONZE,(x,y+14),4)
    d.line(s,LIGHT,(x-7,y),(x-8,y+9),3)
    d.line(s,LIGHT,(x-14,y+11),(x+14,y+11),2)


def _sails(pg,s,x,y):
    d=pg.draw
    for a,b in ((1,1),(-1,1),(-1,-1),(1,-1)):
        def at(r,t=0):
            return x+a*r-b*t,y+b*r+a*t
        d.line(s,INK,at(0),at(39),6)
        d.polygon(s,(230,202,151),[at(12),at(38),at(38,10),at(12,10)])
        for i in range(12,40,5):
            d.line(s,OAK,at(i),at(i,10),2)
        for t in (0,10):
            d.line(s,OAK,at(12,t),at(38,t),2)
    d.circle(s,INK,(x,y),9)
    d.circle(s,BRONZE,(x,y),6)
    d.circle(s,GOLD,(x,y),3)


def fitting(pg,s,job,eave):
    if eave<94 or s.get_width()<132:
        return
    d=pg.draw
    w=s.get_width()
    mid=w//2
    if job=='shrine':
        _bell(pg,s,mid,min(111,eave-6))
    elif job=='mill' and eave>=112:
        _sails(pg,s,mid,eave//2)
    elif job in ('watchhouse','guardhouse','barracks'):
        for x in (23,w-23):
            d.polygon(s,INK,[(x-14,34),(x+14,34),(x+14,eave-23),(x,eave-11),(x-14,eave-23)])
            d.polygon(s,(121,36,33),[(x-12,36),(x+12,36),(x+12,eave-24),(x,eave-14),(x-12,eave-24)])
            block(pg,s,(x-17,33,34,5),GOLD)
            d.polygon(s,GOLD,[(x,45),(x+9,58),(x,72),(x-9,58)])
            d.line(s,LIGHT,(x,45),(x-8,58))
    elif job in ('pottery','smithy'):
        # Blackened kiln flues have a wide foot to spread the load.
        x=mid-15
        d.rect(s,INK,(x-13,7,28,52))
        for y in range(8,58,7):
            for a in (-11,1):
                block(pg,s,(x+a,y,11,7),(124,78,58))
        for y,width in ((6,34),(17,30),(48,33),(57,39)):
            block(pg,s,(x-width//2,y,width,7),(99,94,85))
        d.rect(s,INK,(x-10,5,22,4))
    elif job in ('brewery','inn','archive','school'):
        # Wooden projecting gallery below the upper lights.
        y=eave-20
        block(pg,s,(27,y,w-54,9),OAK)
        for x in range(30,w-27,11):
            block(pg,s,(x,y-16,5,16),OAK)
        block(pg,s,(25,y-17,w-50,5),(152,94,54))
