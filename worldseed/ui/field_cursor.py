"""A brass compass needle with a green enamel inlay and a precise tip."""
from functools import lru_cache

HOTSPOT = (1, 1)


@lru_cache(maxsize=2)
def needle(active=False):
    import pygame as pg
    surface = pg.Surface((32, 32), pg.SRCALPHA)
    ink = (5, 20, 24)
    edge = (255, 238, 171) if active else (255, 211, 119)
    face = (255, 255, 232) if active else (255, 244, 193)
    pg.draw.polygon(surface, ink, [(0,0),(27,12),(18,16),(24,25),(19,29),(12,19),(6,26)])
    pg.draw.polygon(surface, edge, [(1,1),(24,12),(16,15),(22,25),(19,27),(12,17),(7,23)])
    pg.draw.polygon(surface, face, [(1,1),(23,12),(15,13)])
    pg.draw.polygon(surface, (162,94,39), [(2,3),(12,14),(8,20)])
    pg.draw.polygon(surface, ink, [(6,6),(18,12),(13,14),(9,17)])
    pg.draw.polygon(surface, (99,255,212) if active else (38,172,151),
                    [(8,8),(15,12),(12,13),(10,15)])
    if active:
        pg.draw.polygon(surface, edge, [(23,1),(24,4),(28,5),(24,6),(23,10),(22,6),(19,5),(22,4)])
    return surface


def set_pointer(pg, active=False):
    """A native cursor also works over the GPU front buffer and static maps."""
    try:
        pg.mouse.set_cursor(pg.cursors.Cursor(HOTSPOT, needle(active)))
    except pg.error:
        # Some remote displays only implement system cursors.
        try:
            pg.mouse.set_cursor(pg.SYSTEM_CURSOR_HAND if active else pg.SYSTEM_CURSOR_ARROW)
        except pg.error:
            pass
