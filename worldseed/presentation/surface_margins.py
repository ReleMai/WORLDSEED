"""Registered PixelLab tiles and continuous plot edges shared by both clients."""
from functools import lru_cache
from pathlib import Path

from .curtain_walls import NORTH, EAST, SOUTH, WEST

SHEET = Path(__file__).resolve().parents[1] / 'assets' / 'sprites' / 'terrain' / 'field_margins.png'
FURROW = 'core:dev43_plowed_soil_piece'
GRASS, DIRT, PLOUGH, GRAVEL = range(4)


@lru_cache(maxsize=4)
def texture(pg, index):
    image = pg.image.load(str(SHEET))
    if image.get_size() != (256,64):
        raise ValueError('field_margins must contain four 64 px terrain cells')
    return image.subsurface(index*64,0,64,64).copy()


@lru_cache(maxsize=32)
def borders(pg, mask):
    """No hard rectangular skirt. Inside a field, keep the entire furrow.
    Exposed corners fade in both axes and show the underlying biome.
    """
    edge = pg.Surface((32,32),pg.SRCALPHA)
    for y in range(32):
        for x in range(32):
            a, b = min(x,31-x), min(y,31-y)
            h = WEST if x < 16 else EAST
            v = NORTH if y < 16 else SOUTH
            t = min(16 if mask&h else a, 16 if mask&v else b)
            # Matching samples at opposite ends make a continuous margin.
            grit = ((x%31*13 + y%31*17 + (x%31)*(y%31)*7)%23-11)*.19
            t = min(1.,max(0.,(t+grit+1)/8))
            alpha = round(255*t*t*(3-2*t))
            edge.set_at((x,y),(255,255,255,alpha))
    return pg.transform.smoothscale(edge,(64,64))


@lru_cache(maxsize=32)
def bed(pg, links):
    # The central patch is opaque. Thin edges show actual soil and vegetation
    # rather than a fixed neighboring grass color in every climate.
    out = pg.Surface((64,64),pg.SRCALPHA)
    out.blit(texture(pg,PLOUGH),(0,0))
    out.blit(borders(pg,links & 15),(0,0),special_flags=pg.BLEND_RGBA_MULT)
    return out


@lru_cache(maxsize=16)
def approach(pg, links):
    """Common compacted aggregate, shared by both ends of a paving change."""
    out = pg.Surface((64,64),pg.SRCALPHA)
    out.blit(texture(pg,DIRT),(0,0))
    chips = texture(pg,GRAVEL).copy()
    chips.set_alpha(85)
    out.blit(chips,(0,0))
    mask = pg.Surface((64,64),pg.SRCALPHA)
    for side in (NORTH,EAST,SOUTH,WEST):
        if side & links:
            for n in range(20):
                width = 64 if side in (NORTH,SOUTH) else 1
                at = n if side in (NORTH,WEST) else 63-n
                value = round(255*(1-n/20)**2)
                stamp = (0,at,64,1) if width==64 else (at,0,1,64)
                mask.fill((255,255,255,value),stamp,special_flags=pg.BLEND_RGBA_MAX)
    out.blit(mask,(0,0),special_flags=pg.BLEND_RGBA_MULT)
    return out
