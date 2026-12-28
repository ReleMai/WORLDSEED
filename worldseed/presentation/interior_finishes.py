"""Read-only half-metre floor panels, wall returns and threshold artwork."""
from functools import lru_cache
from dataclasses import replace

from .furniture_art import Joinery, GOLD, INK, NUT, LINEN


def interior_camera(camera, plan, zoom):
    """Look into the room at a portal, keeping the actual foot as focus.

    Shifting the projection anchor also updates the inverse camera used for
    pointer commands. The player stays within the central 60% at all zooms.
    """
    if plan is None:
        return camera
    from worldseed.systems.interior_state import UNIT
    scale=max(camera.tile_px,min(68,round(zoom*1.45)))
    def anchor(position, span, pixels):
        half=pixels/(2*scale)
        center=span/2 if span<=half*2 else min(span-half,max(half,position))
        return min(.8,max(.2,.5+(position-center)*scale/pixels))
    return replace(camera,tile_px=scale,
        anchor_x=anchor(camera.center.x,plan.width/UNIT,camera.width_px),
        anchor_y=anchor(camera.center.y,plan.height/UNIT,camera.height_px))


def floor_plate(materials, source):
    """One detailed painting spans 3 metres instead of repeating at 0.5m.

    Keep the exact per-cell visibility geometry. Each cell takes its fixed
    portion of the art, so camera movement and partial observation cannot
    change the floor's texture scale.
    """
    # Standalone interior providers own their UVs and need no GL plate cache.
    from .gpu_scene_bridge import GpuMaterialSource
    if source is None or not isinstance(materials,GpuMaterialSource):
        return None
    key,revision,rgba,w,h=source
    def plate():
        pg=materials.pg
        master=pg.image.frombytes(rgba,(w,h),'RGBA')
        # Pre-filter the detail before it is projected onto 14–28 screen pixels.
        edge=30
        surface=pg.transform.smoothscale(master,(edge*6,edge*6))
        # Compress the contrast of high-frequency mosaics at play scale.
        neutral=pg.transform.smoothscale(surface,(1,1))
        tint=pg.transform.scale(neutral,surface.get_size())
        tint.set_alpha(103)
        surface.blit(tint,(0,0))
        return (f'{key}:floor',revision,pg.image.tobytes(surface,'RGBA'),edge*6,edge*6)
    return materials._read(('floor-plate',key,revision),plate)


@lru_cache(maxsize=2)
def threshold(pg):
    """An open pair of timber leaves on a stone sill, facing the outside."""
    a=Joinery(pg,'exit')
    a.plank(12,94,120,14,(111,101,91))
    for i in range(3):
        a.plank(26,62+12*i,92,13,(164-14*i,130-9*i,88-4*i))
    for s in (-1,1):
        x=72+51*s
        a.post(x,25,103)
        a.plank(x-8,24,16,73,NUT)
        a.oval((166,104,44),x,24,9,9,INK)
        a.oval((255,224,134),x,22,5,6,GOLD)
        a.oval((255,251,205),x,22,2,4)
        # Boards follow the door leaf in perspective, with two iron straps.
        for i in range(4):
            x0=x+s*(4-i*6)
            a.poly((128+8*i,65+7*i,36+4*i),(x0,86-6*i),(x0-s*7,80-6*i),
                   (x0-s*7,32-5*i),(x0,37-5*i))
            a.line((229,163,84),(x0-s*2,80-6*i),(x0-s*2,39-5*i))
        for y in (47,74):
            a.line(INK,(x+s*4,y),(x-s*20,y-21),w=5)
            a.oval(GOLD,x,y-4,2,2)
        a.rose(x-s*16,44,5)
    for y in (74,86):
        a.line(INK,(59,y-4),(72,y+4),(85,y-4),w=6)
        a.line(LINEN,(59,y-5),(72,y+3),(85,y-5),w=3)
    return a.image.subsurface(a.image.get_bounding_rect()).copy()


@lru_cache(maxsize=2)
def door_source(pg):
    image=threshold(pg)
    return ('interior-threshold',1,pg.image.tobytes(image,'RGBA'),*image.get_size())


def wall_return(rect,parts,viewer,scale):
    """Add a bevel on the viewer side of each *observed* wall fragment.

    Never bridge a gap along a wall. Adjacent floor detail fragments stop up
    to 1/8 m short of a wall, so the sill closes that narrow unpainted seam.
    """
    x,y,r,b=rect
    amount=.15*scale
    if r-x>b-y:
        dx=0.
        dy=amount if viewer[1]>(y+b)*.5 else -amount
    else:
        dy=0.
        dx=amount if viewer[0]>(x+r)*.5 else -amount

    def extend(row):
        a,b,c,d=row
        return a+min(0.,dx), b+min(0.,dy), c+max(0.,dx), d+max(0.,dy)
    return extend(rect),tuple(extend(p) for p in parts)


def fit_object(bounds, source, row, scale, walls):
    """Keep tall cutouts readable even when backed against a north wall.

    The base, portal and collision always use the real fixture rectangle.
    Use only already visible wall fragments, never remote plan geometry.
    """
    x0,y0,x1,y1=bounds
    width,height=x1-x0,(y1-y0)*row.height_ratio
    cx=(x0+x1)/2
    if row.kind=='exit':
        # Leave a visible sill either side of the arriving player's boots.
        width,height = width*1.65,height*1.65
        y1+=.18*scale
    if row.kind=='furniture' and not row.flat:
        if row.content_id=='core:scroll_bookcase_piece':
            height=max(height,1.97*scale)
        # An upright cabinet against a partition projects toward the
        # viewer. Shift the painting, never the solid base or LOS mask.
        projected = min(height, width*source[4]/source[3])
        if projected>y1-y0:
            for a,b,c,d in walls.intersect((x0,y1-projected,x1,y0)):
                if c-a>width*.25:
                    y1=max(y1,min(y0,d+.04*scale)+projected)
    factor=min(width/source[3],height/source[4])
    sw,sh=source[3]*factor,source[4]*factor
    return cx-sw/2,y1-sh,cx+sw/2,y1
