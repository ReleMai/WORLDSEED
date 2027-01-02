"""PixelLab trim and scenario paintings. Scale the opaque design, not its transparent canvas."""
from functools import lru_cache
from worldseed.config import PACKAGE_ROOT

ROOT = PACKAGE_ROOT / "assets" / "gatehouse"


@lru_cache(maxsize=18)
def plate(pg, name, size):
    src = pg.image.load(str(ROOT / (name+".png")))
    rect = src.get_bounding_rect(min_alpha=18)
    return pg.transform.scale(src.subsurface(rect), size)


def border(pg, canvas, rect, name):
    pg.draw.rect(canvas, (19, 39, 33), rect.inflate(-10, -10))
    if name == "land":
        canvas.blit(plate(pg,name,rect.size), rect)
    else:
        canvas.blit(trim(pg,name,rect.size),rect)


@lru_cache(maxsize=6)
def trim(pg,name,size):
    # Scale the rails separately. Stretching a corner across a wide monitor
    # used to put its filigree on top of the scenario heading and buttons.
    art = plate(pg,name,(1000,622))
    w,h = size
    result = pg.Surface(size,pg.SRCALPHA)
    cap = max(1,round(h*.065))
    for xa,xb,x,x2 in ((0,136,0,cap),(136,864,cap,w-cap),(864,1000,w-cap,w)):
        for ya,yb,y,y2 in ((0,120,0,cap),(120,502,cap,h-cap),(502,622,h-cap,h)):
            patch = art.subsurface((xa,ya,xb-xa,yb-ya))
            result.blit(pg.transform.scale(patch,(x2-x,y2-y)),(x,y))
    return result


def station_icon(term, iid, point):
    name = iid.partition(':')[2]
    if name.isidentifier() and (ROOT.parent/'sprites'/'structures'/(name+'.png')).is_file():
        term.screen.blit(plate(term.pg, '../sprites/structures/'+name,(29,29)), point)
