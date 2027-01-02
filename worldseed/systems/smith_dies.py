"""Anvil dies in section, shared by the strike model and workshop view."""
from functools import lru_cache
from math import sin, pi

# Each pair is (station along the length, half thickness at the ridge).
PROFILES = {
    "sword": ((0,10),(2,14),(16,15),(17,46),(18,53),(21,48),(22,22),(33,24),(78,19),(89,15),(100,1)),
    "knife": ((0,6),(22,8),(25,21),(29,34),(67,32),(84,24),(100,1)),
    "spear": ((0,17),(5,19),(8,16),(29,11),(32,12),(35,31),(41,36),(72,23),(100,1)),
    "arrow": ((0,10),(30,13),(31,47),(37,49),(61,32),(100,1)),
    "pick": ((0,2),(19,14),(41,22),(43,32),(57,32),(59,21),(82,13),(100,2)),
    "hammer": ((0,30),(3,35),(20,35),(28,27),(39,31),(43,36),(61,36),(68,25),(99,9),(100,5)),
    "sledge": ((0,32),(4,40),(24,40),(30,35),(70,35),(78,40),(96,40),(100,31)),
    "axe": ((0,22),(4,26),(27,27),(30,36),(43,32),(57,22),(68,24),(93,64),(98,42),(100,2)),
    "hoe": ((0,24),(23,28),(27,16),(52,11),(82,21),(99,47),(100,34)),
    "helmet": ((0,5),(4,23),(15,44),(35,61),(54,65),(73,60),(92,43),(94,22),(100,17)),
    "shield": ((0,42),(3,53),(25,60),(59,53),(78,38),(100,3)),
    "tower": ((0,44),(8,57),(92,57),(100,44)),
    "vest": ((0,40),(8,58),(19,61),(29,40),(45,62),(78,60),(86,49),(99,54),(100,38)),
    "glove": ((0,50),(22,33),(50,45),(71,38),(92,30),(100,17)),
    "sickle": ((0,8),(19,9),(23,18),(50,19),(77,12),(100,1)),
    "saw": ((0,9),(8,26),(83,22),(100,10)),
    "tongs": ((0,19),(40,9),(57,14),(62,21),(69,12),(79,25),(96,19),(100,10)),
    "lockpick": ((0,15),(31,12),(36,5),(84,4),(92,9),(97,10),(100,1)),
    "rivet": ((0,14),(5,38),(14,44),(20,44),(21,18),(94,18),(100,12)),
    "auger": ((0,14),(19,14),(25,22),(89,21),(97,12),(100,1)),
    "wedge": ((0,27),(4,31),(34,28),(96,8),(100,5)),
    "sheet": ((0,30),(3,39),(97,39),(100,30)),
    "loop": ((0,4),(7,24),(28,40),(50,44),(72,40),(93,24),(100,4)),
    "bar": ((0,17),(3,23),(97,23),(100,17)),
}
FAMILIES = {"spear":"trident fork", "sickle":"hook", "hammer":"mace maul", "knife":"cleaver",
            "wedge":"chisel awl driver plane adze", "hoe":"mattock spade", "loop":"lure wire hoops spinner",
            "sheet":"plates screen offcuts hinge", "rivet":"fasteners", "tongs":"shears", "glove":"gauntlets"}


@lru_cache(maxsize=192)
def family(rid):
    name=rid.split(":")[-1]
    for k in ("lockpick","tower","sledge",*PROFILES):
        if k in name or any(t in name for t in FAMILIES.get(k,"").split()):
            return k
    return "bar"


@lru_cache(maxsize=192)
def geometry(rid):
    # The pattern's die sets the taper, camber and depth of the cutting edge.
    k=family(rid)
    knots=PROFILES[k]
    stamp=sum((i+1)*ord(c) for i,c in enumerate(rid))
    cross=[]
    for x in range(257):
        u=x/256
        for (a,y),(b,z) in zip(knots,knots[1:]):
            if a<=u*100<=b:
                r=y+(z-y)*(u*100-a)/(b-a)
                break
        y=0
        if k=="pick":
            y=65*(2*u-1)**2-25
        elif k=="helmet":
            y=48-r
        elif k=="sickle":
            y=(.5-sin(pi*u))*95
        elif k=="lockpick":
            y=-26*max(0,10*u-9)
            if "tempered" in rid:
                y-=16*max(0,1-abs(u-.78)*12)
        elif k=="knife":
            y=r*.67-19
        elif k=="saw":
            r+=x%7
        elif k=="auger":
            r+=3*sin(u*16*pi)
        elif k=="hoe":
            y=(u**3-.5)*52
        elif k=="hammer" and "claw" in rid:
            y=48*max(0,2*u-1)**2
        elif k=="hammer" and "geologists" in rid:
            y=38*max(0,2*u-1)**2
            r*=1-.72*max(0,2*u-1)
        elif k=="wedge" and "adze" in rid:
            y=47*u**3-14
            r+=16*u**2
        elif k=="spear" and "barbed" in rid:
            r+=16*max(0,1-abs(u-.61)*17)
        if rid:
            r*=.9+.18*(stamp%19)/18+.08*(u-.5)*((stamp//19)%5-2)
        cross.append((round(y-r,2),round(y+r,2)))
    return cross
