"""Bounded inward-only sight feathering over detached, authorized rectangles."""
from functools import lru_cache
from hashlib import blake2b
from math import ceil
from .gl_worldspace import SightMask
from .interior_clip_index import union_rects


@lru_cache(maxsize=4)
def _pixels(rectangles, width, height, radius, ground, roofs):
    import pygame as pg
    surface=pg.Surface((width,height),pg.SRCALPHA)
    # Visible roof silhouettes keep their colour under the mist. They
    # cannot admit rain, splashes or weather through the alpha channel.
    for a,b,c,d in roofs:
        pg.draw.rect(surface,(255,0,0,0),(a,b,c-a,d-b))
    for a,b,c,d in rectangles:
        pg.draw.rect(surface,(255,255,255,255),(a,b,c-a,d-b))
    for _ in range(3):
        surface=pg.transform.box_blur(surface,radius,repeat_edge_pixels=False)
    # Erode before easing: even concave stair corners disappear inside the
    # authorized boundary. Blur alone leaves visible square scissor edges.
    # The steeper indoor threshold can erase a one-cell alley. Exterior
    # ground already has exact geometry limits and needs less erosion.
    edge, core = (.62, .80) if ground else (.78, 1.)
    def value(a):
        t=max(0.,min(1.,(a/255.-edge)/(core-edge)))
        return round(255*t*t*(3-2*t))
    rgba=bytearray(pg.image.tobytes(surface,'RGBA'))
    # The post pass can ease the mist across the live/memory seam with
    # raw coverage. Only alpha is allowed to attenuate weather and sprites.
    rgba[3::4]=rgba[3::4].translate(bytes(value(a) for a in range(256)))
    rgba=bytes(rgba)
    return ('sight-mask:'+blake2b(rgba,digest_size=12).hexdigest(),1,rgba,width,height)


def sight_mask(rectangles, scale, *, ground=False, roofs=(), indoor=False):
    # The mask paints opaque coverage. Already-batched interior scissors can
    # overlap without requiring another sweep-line union before the blur.
    parts=tuple(rectangles) if indoor else union_rects(rectangles)
    extent=(*parts,*roofs)
    if not extent:return None
    feather=max(8.,scale*.8)
    left=min(r[0] for r in extent)-feather*2
    top=min(r[1] for r in extent)-feather*2
    right=max(r[2] for r in extent)+feather*2
    bottom=max(r[3] for r in extent)+feather*2
    resolution=144 if indoor else 256
    step=max(1.,(right-left)/resolution,(bottom-top)/resolution)
    width=min(256,ceil((right-left)/step))
    height=min(256,ceil((bottom-top)/step))
    def raster(rows):
        return tuple((ceil((a-left)/step-.5),ceil((b-top)/step-.5),
                      ceil((c-left)/step-.5),ceil((d-top)/step-.5)) for a,b,c,d in rows)
    source=_pixels(raster(parts),width,height,max(1,round(feather*.42/step)),ground,raster(roofs))
    return SightMask(*source,(left,top,left+width*step,top+height*step))


@lru_cache(maxsize=2)
def weather_window(cells, scale, roofs=frozenset()):
    """Weather and mist coverage, kept in world pixels across camera pans."""
    def rects(rows):
        return tuple((x*scale,y*scale,(x+1)*scale,(y+1)*scale) for x,y,_ in rows)
    return sight_mask(rects(cells), scale*1.35, roofs=union_rects(rects(roofs)))


def mask_for_bounds(mask,bounds):
    """Skip shader work for a patch whose complete bilinear footprint is opaque."""
    if mask is None:return None
    from math import floor
    a,b,c,d=mask.bounds
    x,y,x1,y1=bounds
    left=max(0,floor((x-a)*mask.image_w/(c-a)-.5))
    top=max(0,floor((y-b)*mask.image_h/(d-b)-.5))
    right=min(mask.image_w,ceil((x1-a)*mask.image_w/(c-a)+.5))
    bottom=min(mask.image_h,ceil((y1-b)*mask.image_h/(d-b)+.5))
    for row in range(top,bottom):
        alpha=mask.rgba[(row*mask.image_w+left)*4+3:(row*mask.image_w+right)*4:4]
        if alpha and min(alpha)<255:return mask
    return None
