"""PixelLab backplates, frames and seven-frame workshop loops."""
from functools import lru_cache
from .field_style import ART


@lru_cache(maxsize=12)
def sheet(pg, key):
    return pg.image.load(str(ART/"smithing"/(key+".png")))


@lru_cache(maxsize=64)
def scene(pg, key, size=(240,114), frame=None):
    source = sheet(pg,key)
    if frame is not None:
        if key=="steamFX":
            source = source.subsurface((64*(frame%7),0,64,43))
        else:
            source = source.subsurface((64*(frame%7),0,64,64))
    elif key!="trim":
        source = source.subsurface((7,13,226,93))
    return pg.transform.scale(source,size)


def banner(bench, label, y, width):
    bench.canvas.blit(scene(bench.pg,"trim",(width,53)),(18,y-30))
    bench.text(label,18+width//2,y,25,(248,208,132),"center",title=True)
