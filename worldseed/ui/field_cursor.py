"""A brass compass needle with a green enamel inlay and a precise tip."""
from functools import lru_cache

HOTSPOT = (1, 1)


@lru_cache(maxsize=6)
def needle(active=False, size=48):
    """Draw high-contrast gilt facets at 4x, then antialias just once."""
    import pygame as pg
    scale = 4
    surface = pg.Surface((48*scale, 48*scale), pg.SRCALPHA)
    ink, bronze = (5, 20, 24), (144, 78, 36)
    ivory, gold = (255, 250, 222), (255, 210, 113)

    def facet(color, *points):
        pg.draw.polygon(surface, color, [(x*scale, y*scale) for x,y in points])

    facet(ink, (0,0), (39,19), (25,23), (33,39), (25,44), (17,27), (8,38))
    facet(gold, (2,2), (34,19), (22,22), (30,38), (26,41), (17,24), (9,33))
    facet(ivory, (2,2), (34,19), (19,20))
    facet(bronze, (3,4), (16,21), (10,30))
    facet(ink, (7,8), (28,19), (19,21), (12,27))
    facet((14,104,102), (10,11), (24,19), (18,20), (13,24))
    facet((96,231,200), (10,11), (24,19), (18,20))
    facet(bronze, (21,25), (28,38), (26,39))
    facet(ivory, (18,23), (20,26), (23,26), (20,28), (20,31), (18,28), (15,28), (18,26))
    if active:
        facet(gold, (23,0),(24,4),(28,5),(24,6),(23,10),(22,6),(19,5),(22,4))
    return pg.transform.smoothscale(surface, (size, size))


def set_pointer(pg, active=False, *, size=48):
    """One native pointer for world, menus, atlas and modal transitions."""
    try:
        pg.mouse.set_cursor(pg.cursors.Cursor(HOTSPOT, needle(active, size)))
    except (pg.error, ValueError):
        # Some remote displays only implement system cursors.
        try:
            pg.mouse.set_cursor(pg.SYSTEM_CURSOR_HAND if active else pg.SYSTEM_CURSOR_ARROW)
        except pg.error:
            pass
