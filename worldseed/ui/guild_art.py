"""PixelLab sheets shared by both game renderers. All measurements are UI pixels."""
from functools import lru_cache
from worldseed.config import PACKAGE_ROOT

_ROOT = PACKAGE_ROOT / "assets" / "guild"
_SHEETS = {
    "weather": ("clear", "cloudy", "rain", "storm", "fog", "snow"),
    "care": ("external", "internal", "nutrition", "recovery"),
    "pack": ("rucksack", "scales", "coins", "helmet"),
    "trades1": ("campfire", "forge", "workbench", "millstone"),
    "trades2": ("bakery_oven", "butcher_table", "tanning_frame", "loom"),
    "trades3": ("pottery_wheel", "brewery_vat", "herbalist_table", "masonry_bench"),
    "trades4": ("smoke_rack", "recipes", "discovery", "salvaging"),
}
PANEL_ASSETS = tuple(f'assets/guild/{sheet}.png' for sheet in (*_SHEETS, 'frame'))
_CELLS = {key: (name, index, len(keys)//2)
          for name, keys in _SHEETS.items() for index, key in enumerate(keys)}


@lru_cache(maxsize=8)
def _sheet(name):
    import pygame as pg
    return pg.image.load(str(_ROOT / (name + ".png")))


@lru_cache(maxsize=128)
def _icon(key, size):
    import pygame as pg
    name, index, columns = _CELLS[key]
    sheet = _sheet(name)
    cell = sheet.get_width()//columns
    sprite = sheet.subsurface((index%columns*cell, index//columns*cell, cell, cell))
    sprite = sprite.subsurface(sprite.get_bounding_rect(min_alpha=32))
    result = pg.Surface((size, size), pg.SRCALPHA)
    dest = sprite.get_rect().fit(result.get_rect())
    result.blit(pg.transform.smoothscale(sprite, dest.size), dest)
    return result


def icon(pg, key, size):
    """Returns a shared transparent square. Callers must not tint it in place."""
    return _icon(key, max(1, min(192, int(size))))


@lru_cache(maxsize=6)
def _frame(width, height):
    import pygame as pg
    src = _sheet('frame')
    src = src.subsurface(src.get_bounding_rect(min_alpha=24))
    out = pg.Surface((width, height), pg.SRCALPHA)
    # Keep the cast corners square and stretch only the straight rules.
    corner = min(31, width//3, height//3)
    xs = (0, 34, src.get_width()-34, src.get_width())
    ys = (0, 24, src.get_height()-24, src.get_height())
    xx = (0, corner, width-corner, width)
    yy = (0, corner, height-corner, height)
    for j in range(3):
        for i in range(3):
            source = src.subsurface(xs[i], ys[j], xs[i+1]-xs[i], ys[j+1]-ys[j])
            out.blit(pg.transform.scale(source, (xx[i+1]-xx[i], yy[j+1]-yy[j])), (xx[i],yy[j]))
    return out


def frame(pg, target, box):
    area = pg.Rect(box)
    if area.w >= 3 and area.h >= 3:
        target.blit(_frame(*area.size), area)
