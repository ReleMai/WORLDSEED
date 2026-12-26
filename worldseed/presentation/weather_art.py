"""Small runtime drawings for unlit stations and software atmosphere."""
from math import sin

from worldseed.core.rng import hash_u64


def cold_station(pg, structure_id):
    """A rain-soaked pit or cold oven, keyed to the same fixture as crafting."""
    art = pg.Surface((48,48), pg.SRCALPHA)
    draw = pg.draw
    draw.ellipse(art, (22,24,30,95), (4,34,40,11))
    if structure_id == 'core:bakery_oven':
        draw.rect(art, (51,42,39), (29,6,9,23))
        draw.rect(art, (95,79,71), (30,7,6,17))
        draw.rect(art, (67,56,51), (27,5,12,5))
        draw.ellipse(art, (53,45,40), (5,14,38,31))
        draw.ellipse(art, (131,100,79), (7,15,33,27))
        draw.ellipse(art, (78,63,56), (11,21,26,23))
        draw.ellipse(art, (33,29,29), (14,24,20,19))
        draw.rect(art, (41,36,33), (9,39,30,5))
        draw.line(art, (137,121,102), (9,39),(38,39),2)
    else:
        draw.ellipse(art, (46,43,41), (7,27,35,15))
        for i,(x,y) in enumerate(((9,30),(16,27),(24,27),(32,28),(37,32),(7,34),
                                  (12,37),(19,39),(27,39),(35,37))):
            draw.ellipse(art,(36,37,40),(x-3,y-2,10,7))
            draw.ellipse(art,(89+i%3*9,91+i%3*8,91+i%3*8),(x-2,y-2,8,5))
            draw.line(art,(166,169,163),(x,y-1),(x+2,y-1))
        for a,b in (((15,35),(32,30)),((16,29),(31,36))):
            draw.line(art,(30,25,21),a,b,5)
            draw.line(art,(88,62,48),a,b,2)
        draw.line(art,(116,125,129),(18,36),(23,36))
    return art


def mist_tile(pg, seed, night):
    """Wrap both axes before upscaling to avoid seams on moving fog banks."""
    small = pg.Surface((14,10), pg.SRCALPHA)
    rgb = (59,78,95) if night else (187,202,210)
    for y in range(10):
        for x in range(14):
            value = hash_u64(seed, 'weather-art:mist', x%13, y%9) % 124
            small.set_at((x,y), (*rgb,18+value))
    return pg.transform.smoothscale(small,(768,320))


def fog_surface(pg, tile, frame, offset):
    layer = pg.Surface((frame.width,frame.height), pg.SRCALPHA)
    for x in range(-offset[0]%768-768,frame.width,768):
        for y in range(-offset[1]%320-320,frame.height,320):
            layer.blit(tile,(x,y))
    layer.set_alpha(round(frame.weather.fog*2.35))
    return layer


def snow_surface(pg, frame, flakes):
    layer = pg.Surface((frame.width,frame.height), pg.SRCALPHA)
    t = frame.elapsed_ms/1000.
    w = frame.weather
    for x,y,depth in flakes:
        py = (y+(36+w.wind_dy*.006)*t*depth) % max(1,frame.height)
        px = (x+w.wind_dx*.026*t*depth+sin(t+py*.023)*4) % max(1,frame.width)
        pg.draw.circle(layer,(208,225,237,round((93 if w.night else 143)*depth)),
                       (round(px),round(py)), 1 if depth<1 else 2)
    return layer
