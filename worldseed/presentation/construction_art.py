"""Unfinished cabin segments and bounded views of large completed homes."""
from dataclasses import replace
from functools import lru_cache

from .gl_worldspace import SpriteCommand
from .worldspace import WorldFoot


def capture_sites(sim, cells):
    lookup = getattr(getattr(sim,'homestead',None), 'unfinished_segment', None)
    if not lookup:
        return ()
    modules = {}
    for cell in cells:
        part = lookup(cell)
        if part:
            modules.setdefault(part, []).append(cell)
    return tuple((*key,tuple(sorted(points))) for key,points in sorted(modules.items()))


def roof_sections(shell, cells):
    """Page only the admitted modules. A partial page never adds a door."""
    left,top,_,_ = shell.bounds
    pages = {}
    for x,y,z in cells:
        origin = left+(x-left)//12*12, top+(y-top)//12*12
        pages.setdefault(origin,set()).add((x,y,z))
    for (a,b), visible in sorted(pages.items()):
        modules = {(a+(x-a)//3*3,b+(y-b)//3*3) for x,y,z in visible}
        points = tuple(sorted((x+i,y+j) for x,y in modules for i in range(3) for j in range(3)))
        x,y = zip(*points)
        door = shell.entrance in points
        yield replace(shell,footprint=points,bounds=(min(x),min(y),max(x),max(y)),
                      entrance=shell.entrance if door else None,
                      door_uid=shell.door_uid if door else '',
                      entrances=shell.entrances if door else (),
                      door_uids=shell.door_uids if door else ()), visible


@lru_cache(maxsize=4)
def _art(stage):
    import pygame as pg
    surface = pg.Surface((144,144),pg.SRCALPHA)
    ink = (47,31,26)
    def bar(box, light, body, dark=ink):
        x,y,w,h = box
        pg.draw.rect(surface,dark,box)
        pg.draw.rect(surface,body,(x+1,y+1,w-2,h-2))
        pg.draw.line(surface,light,(x+1,y+1),(x+w-2,y+1))
    timber = ((222,166,94),(138,80,46))
    pg.draw.rect(surface,(56,40,29,95),(3,4,138,138))
    for d in (7,136):
        pg.draw.line(surface,(242,199,127),(7,d),(136,d),2)
        pg.draw.line(surface,(242,199,127),(d,7),(d,136),2)
    if stage:
        for d in range(0,130,13):
            gray = 110+d*29%24
            stone = ((195,180,149),(gray+12,gray,gray-17))
            for p in (7,127):
                bar((p,7+d,10,13),*stone)
                if p==7 or not 41<d<84:
                    bar((7+d,p,13,10),*stone)
    for i in range(6):
        bar((26+i%2*4,74+i*6,44,8),*timber)
    for x in (7,136):
        for y in (7,136):
            if stage>=2:
                bar((x-5,2 if y==7 else 102,11,35),*timber)
                bar((x-2,4 if y==7 else 104,3,29),(235,170,110),(179,112,75))
            bar((x-5,y-6,11,11),*timber)
            pg.draw.circle(surface,(89,52,32),(x,y-1),3,1)
    if stage>=2:
        for y in (5,100):
            bar((3,y,138,8),*timber)
        for x in (8,43,92,128):
            bar((x,6,8,102),*timber)
    if stage>=3:
        for j in range(8):
            y = 7+j*12
            for x in range(6,132,18):
                if j>=4 and x>83:
                    continue
                bar((x,y,18,13),(199,154,84),(146+j%3*8,95,51))
                pg.draw.line(surface,(114,68,41),(x+13,y+4),(x+13,y+11))
        bar((2,43,140,9),*timber)
    return pg.image.tobytes(surface,'RGBA')


def site_commands(segments,camera,offset):
    ox,oy = offset
    def box(x,y,n):
        a,b = camera.to_screen(WorldFoot(x,y,0))
        c,d = camera.to_screen(WorldFoot(x+n,y+n,0))
        return a+ox,b+oy,c+ox,d+oy
    for x,y,stage,cells in segments:
        yield SpriteCommand(f'foundation:{x}:{y}',f'building-site-{stage}',1,
            _art(stage),144,144,box(x,y,3),tuple(box(i,j,1) for i,j,z in cells))
