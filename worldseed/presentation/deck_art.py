"""Small cached decorations for a playable deck. No ocean terrain is sampled."""
from functools import lru_cache


@lru_cache(maxsize=4)
def art(pg, kind):
    if kind == "sea":
        # Shallow ripples and foam crescents over a deep teal wash. One plate
        # spans the frame. This is open water, never a view of hidden land.
        image = pg.Surface((768,432),pg.SRCALPHA)
        for y in range(432):
            depth = min(255,abs(y-154))
            pg.draw.line(image,(12,58-depth//10,73-depth//11),(0,y),(768,y))
        for i in range(610):
            x = (i*271 + (i//6)*467)%799 - 16
            y = (i*59 + (i//7)*89)%432
            width = 3 + (i*31)%15
            tint = ((26,83,92),(19,72,88),(22,65,76),(39,100,108))[i%4]
            pg.draw.lines(image,tint,False,[(x,y),(x+4,y-1),(x+width+4,y),
                                            (x+width+7,y-1)])
            if i%13 == 0:
                pg.draw.line(image,(84,137,138),(x+3,y-2),(x+width,y-2))
        return image

    surface = pg.Surface((104,104),pg.SRCALPHA)
    ink,wood,edge = (47,28,22),(153,80,36),(224,149,66)
    brass = (248,201,105)
    if kind == "helm":
        # Oak wheel with eight spokes, a brass boss and a short pedestal.
        pg.draw.rect(surface,ink,(42,39,20,60))
        pg.draw.rect(surface,wood,(45,41,14,54))
        pg.draw.rect(surface,edge,(34,91,36,6))
        for dx,dy in ((45,0),(32,32),(0,45),(-32,32)):
            x,y = 52-dx,48-dy
            a,b = 52+dx,48+dy
            for color,thick in ((ink,8),(wood,5),(edge,2)):
                pg.draw.line(surface,color,(x,y),(a,b),thick)
            for point in ((x,y),(a,b)):
                pg.draw.circle(surface,ink,point,5)
                pg.draw.circle(surface,edge,point,3)
        for radius,thick,color in ((35,11,ink),(33,7,wood),(34,2,edge),
                                    (12,0,ink),(10,0,brass),(6,0,wood),(3,0,edge)):
            pg.draw.circle(surface,color,(52,48),radius,thick)
    else:
        # Banded mast, belaying ropes and a scarlet pennant.
        pg.draw.ellipse(surface,ink,(20,79,54,22))
        pg.draw.ellipse(surface,wood,(23,80,48,16))
        for x in (5,91):
            pg.draw.line(surface,ink,(46,24),(x,86),5)
            pg.draw.line(surface,edge,(46,24),(x,86),2)
        pg.draw.rect(surface,ink,(34,5,24,87))
        pg.draw.rect(surface,wood,(37,7,18,83))
        pg.draw.rect(surface,edge,(39,7,5,81))
        for y in (9,31,72,80):
            pg.draw.rect(surface,ink,(32,y,28,7))
            pg.draw.line(surface,brass,(35,y+1),(54,y+1),2)
        pg.draw.polygon(surface,(195,64,40),((55,8),(99,16),(76,20),(90,29),(55,25)))
        pg.draw.line(surface,brass,(56,9),(91,15),2)
    return surface


@lru_cache(maxsize=4)
def texture(pg, kind):
    image = art(pg,kind)
    return ("deck:"+kind,1,pg.image.tobytes(image,"RGBA"),*image.get_size())
