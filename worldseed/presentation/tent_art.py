"""Stitched canvas, tied seams and ridge poles on the facade pixel grid."""
from math import sin, pi

from .civic_art import block, shade
from .shop_signs import INK

OAK = (103,62,37)
CORD = (199,156,97)
LINEN = (192,162,117)


def flaps(pg, base, opened):
    """Draw the cloth back towards its ties, leaving a shadow under the ridge."""
    s = pg.Surface((48,80))
    s.fill((32,24,25))
    d = pg.draw
    for side in (-1,1):
        edge = 24+24*side
        points = [(edge,0)]
        for y in range(0,81,2):
            gap = round(opened*(8+12*sin(y*pi/101))*min(1,y/32))
            points.append((24+side*gap,y))
        d.polygon(s,shade(base,-7 if side<0 else -18),points+[(edge,80)])
        d.lines(s,INK,False,points,2)
        for x,y in points[1::2]:
            d.line(s,CORD,(x+side,y),(x+side,y+1))
        for off in (5,12,16):
            path = [(x+side*off,y) for x,y in points[1:]]
            d.lines(s,shade(base,-34),False,path,2)
            d.lines(s,shade(base,15),False,[(x+side,y) for x,y in path])
    return s


def pavilion(pg, surface, job, base, seed, doors, cols):
    w,h = surface.get_size()
    if min(w,h)<92:
        # Small side wings still have hems and plaited ropes.
        return pg.transform.scale(pavilion(pg,pg.Surface((144,144),pg.SRCALPHA),
                                           job,base,seed,doors,cols),(w,h))
    d = pg.draw
    cx = w//2
    captain = job=="captain_pavilion"
    peak = 30 if captain else 13
    eave = max(peak+13,h-88)
    inset = min(16,w//10)
    low = h-4
    half = min(w//4,20) if captain else w//4
    collar = (132,65,44) if captain else shade(base,-38)
    panels = max(6,cols*2)
    # Broad wall of hanging cloth. An angled fold is sewn into each panel.
    d.rect(surface,INK,(inset-2,eave-2,w-2*inset+4,low-eave+4))
    bay = (w-2*inset)/panels
    for i in range(panels):
        a,b = round(inset+i*bay),round(inset+(i+1)*bay)
        c = shade(base,5 if i%2 else -6)
        d.rect(surface,c,(a,eave,b-a,low-eave))
        d.polygon(surface,shade(c,-24),[(a,eave),(a+5,eave),(b-4,low),(a+6,low)])
        d.line(surface,shade(c,16),(a+5,eave),(b-3,low))
        d.line(surface,shade(c,-40),(a,eave),(a,low))
        for y in range(eave+11,low-4,7):
            d.line(surface,shade(c,35),(a+1,y),(a+1,y+2))
    block(pg,surface,(inset,low-6,w-2*inset,7),collar)
    # Narrow ridge and flared, individually lit gores. Vary the seam
    # positions by construction identity without touching simulation RNG.
    def seam(i):
        q = i/panels-.5
        return round(cx+2*half*q), round(cx+(w-10)*q)
    for i in range(panels):
        a,x = seam(i)
        b,y = seam(i+1)
        edge = round((x+y)/2),eave+6+(i+seed)%3
        tint = LINEN if captain and i in (1,panels-2) else base
        light = 27-round(29*i/panels)+(seed+i*3)%11
        c = shade(tint,light)
        mid = (x+y)//2
        d.polygon(surface,c,[(a,peak),(b,peak),(y,eave),edge,(x,eave)])
        d.polygon(surface,shade(c,-18),[(b,peak),(y,eave),(mid,eave)])
        d.line(surface,shade(c,18),(a+1,peak),(mid,eave-6))
        d.line(surface,shade(c,-45),(a,peak),(x,eave))
        d.line(surface,shade(c,31),(a+1,peak),(x+1,eave))
        d.lines(surface,INK,False,[(x,eave),edge,(y,eave)],3)
        d.lines(surface,collar,False,[(x,eave-4),(edge[0],edge[1]-4),(y,eave-4)],5)
        d.line(surface,shade(c,32),(x,eave-7),(mid,eave-5))
    block(pg,surface,(cx-half-4,peak-4,2*half+8,7),OAK)
    d.line(surface,CORD,(cx-half,peak-3),(cx+half,peak-3))
    for side in (-1,1):
        def pole(t):
            return cx+side*t
        u,v,z = pole(half),pole(cx-5),pole(cx-3)
        d.line(surface,INK,(u,peak-1),(v,eave),3)
        d.line(surface,CORD,(u,peak),(v,eave))
        d.line(surface,INK,(v,eave),(z,low),3)
        d.line(surface,CORD,(v,eave),(z,low))
        block(pg,surface,(z-3,low-11,6,13),OAK)
        for rise in (5,7):
            d.line(surface,CORD,(z-3,low-rise),(z+3,low-rise))
        d.circle(surface,INK,(u,peak-1),5)
        d.circle(surface,CORD,(u,peak-2),3)
    if captain:
        d.line(surface,INK,(cx,2),(cx,peak),4)
        d.line(surface,CORD,(cx,1),(cx,peak))
        d.polygon(surface,INK,[(cx+1,3),(cx+39,8),(cx+25,13),(cx+33,18),(cx+1,19)])
        d.polygon(surface,base,[(cx+2,5),(cx+33,9),(cx+20,13),(cx+27,16),(cx+2,17)])
        d.polygon(surface,LINEN,[(cx+4,10),(cx+10,6),(cx+16,10),(cx+10,15)])
    if w>=165:
        from .shop_signs import plaque
        available = [i for i in range(1,cols-1) if i not in doors]
        if available:
            badge = {'captain_pavilion':'command_post','raider_tent':'armory','loot_tent':'treasury'}
            x = round((available[0]+.5)*w/cols)
            surface.blit(pg.transform.scale(plaque(pg,badge[job]),(35,40)),(x-17,eave+6))
    return surface
