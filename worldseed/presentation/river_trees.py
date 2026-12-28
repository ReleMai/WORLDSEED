"""Seasonal riverbank silhouettes. Every layer shares the same root socket."""
from math import sin
from random import Random


_FOLIAGE = {
    'spring': ((47,81,49), (81,123,61), (131,160,73), (193,193,101)),
    'summer': ((33,63,47), (56,95,52), (95,133,60), (157,172,79)),
    'autumn': ((91,55,35), (151,82,38), (198,126,48), (238,184,78)),
    'winter': ((50,62,66), (76,88,85), (127,140,136), (190,198,191)),
}


def _branch(pg, surface, points, width, birch):
    bark = ((49,39,34), (155,141,114), (227,214,175)) if birch else (
        (41,32,29), (94,67,43), (148,110,64))
    for i, (a,b) in enumerate(zip(points, points[1:])):
        w = max(1, round(width * (1-i/len(points))))
        pg.draw.line(surface, bark[0], a, b, w+2)
        pg.draw.line(surface, bark[1], a, b, w)
        if w > 3:
            pg.draw.line(surface, bark[2], (a[0]-w//4,a[1]), (b[0]-w//4,b[1]), max(1,w//4))


def tree_layer(pg, species, layer, season):
    """Paint on a material-cache miss. No sampling of simulation or neighbors."""
    birch = species == 'birch'
    s = pg.Surface((192,192), pg.SRCALPHA)
    rng = Random('worldseed:riverbank-art:v1:'+species)
    if layer == 'shadow':
        for i in range(12):
            pg.draw.ellipse(s, (20,23,25,6+i*8), (12+i*6, 62+3*i, 168-12*i, 84-i*6))
        return s
    centers = [(44,87),(149,85),(73,93),(125,70),(48,56),(93,61),(134,44),(83,32),(105,25)]
    if layer == 'trunk':
        for x in (71,83,99,114,122):
            _branch(pg, s, [(95,164),(93+x%8,178),(x,184)], 6, birch)
        _branch(pg,s,[(96,182),(96,153),(88,128),(97,88),(89,52),(104,24)],
                10 if birch else 16, birch)
        if birch:
            for y in range(139,180,6):
                pg.draw.line(s,(65,52,42),(91+(y%3),y),(97+(y%4),y+1),2)
        for x,y in centers:
            elbow = (int(.65*x+33),y+17)
            _branch(pg,s,[(92,min(145,y+57)),elbow,(x,y-10)],5,birch)
            _branch(pg,s,[elbow,(x+15,y-2)],2,birch)
        return s
    palette = _FOLIAGE[season]
    winter = season == 'winter'
    for index, (x,y) in enumerate(centers):
        # Twig fans stay visible between birch leaf clusters and in winter.
        for _ in range(16):
            tip = (x+rng.randint(-24,24),y+rng.randint(-20,3))
            pg.draw.line(s,(78,62,46),(x,y+6),tip)
        if not birch:
            # Several layers of drooping runners, with intermittent daylight
            # between the clumps. Their ends stay above the ground anchor.
            for k in range(-26,27,2):
                length = rng.randint(38,77) - abs(k)//2
                shade = (index+k)%3
                last = (x+k, y)
                for step in range(2,length,3):
                    point = (x+k+round(sin(step*.13+k)*2)+step*k//200,y+step)
                    pg.draw.line(s, (72,64,48) if winter else palette[shade],last,point,1 if winter else 3)
                    if not winter:
                        pg.draw.line(s,palette[shade+rng.randrange(2)],point,(point[0]-2,point[1]+4),2)
                    last=point
        if not winter:
            pg.draw.ellipse(s,palette[0],(x-25,y-15,50,33))
        for _ in range(34 if winter else 180):
            dx,dy=rng.randint(-32,32),rng.randint(-21,24)
            if (dx/32)**2+(dy/22)**2 > 1 or (winter and dy>0):
                continue
            tone=max(0,min(3,1+(-dy-dx//2)//13 + rng.randrange(2)))
            pg.draw.ellipse(s,palette[tone],(x+dx,y+dy, rng.randint(4,10),rng.randint(3,7)))
    return s
