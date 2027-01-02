"""Public regional facades, selected from PixelLab sheets by stable plan identity."""
from functools import lru_cache
from hashlib import blake2b
import json

from worldseed.config import PACKAGE_ROOT
from worldseed.systems.settlement_regions import STYLES

HOMES = ("house", "cottage", "residence", "outskirt_camp")
DUNE_ATLAS = PACKAGE_ROOT / "assets/atlases/dune_court.png"


@lru_cache(maxsize=1)
def _dune_index():
    return json.loads(DUNE_ATLAS.with_suffix(".json").read_text(encoding="utf-8"))


def dune_slot(job, uid):
    """Keep the same facade before and after its interior is first seen."""
    choices = _dune_index()["variants"].get("residence" if job in HOMES else job)
    if not choices:
        return None
    key = blake2b(uid.encode("utf-8"), digest_size=4).digest()
    return choices[int.from_bytes(key, "big") % len(choices)]


@lru_cache(maxsize=1)
def _dune_sheet(pg):
    return pg.image.load(str(DUNE_ATLAS))


@lru_cache(maxsize=128)
def dune_plate(pg, slot):
    index = _dune_index()
    row, col = divmod(slot, index["columns"])
    cell = index["cell"]
    sprite = _dune_sheet(pg).subsurface((col*cell, row*cell, cell, cell))
    return sprite.subsurface(sprite.get_bounding_rect(min_alpha=32))


def _adobe_annex(pg, facade, clay):
    """A low, capped adobe wall for a single bay or a shallow courtyard return."""
    from .civic_art import block, shade
    w, h = facade.get_size()
    ink = (54, 31, 24)
    cap = min(9, h//5)
    facade.fill(ink, (0, cap, w, h-cap))
    for y in range(cap+7, h-6, 9):
        for x in range(-8*(y//9 % 2), w, 17):
            tone = (x*13+y*37) % 25 - 12
            block(pg, facade, (x, y, 17, 9), shade(clay, tone), 1)
    for x in range(0, w, 19):
        pg.draw.rect(facade, ink, (x, 0, 13, cap+2))
        block(pg, facade, (x+2, 2, 9, cap), shade(clay, 20))
    block(pg, facade, (0, cap, w, 6), shade(clay, 22))
    block(pg, facade, (0, h-7, w, 7), shade(clay, -35))
    pg.draw.rect(facade, ink, (0, cap, w, h-cap), 2)
    if h > 84 and w >= 28:
        x = w//2
        pg.draw.rect(facade, ink, (x-5, cap+21, 10, 23), border_radius=4)
        pg.draw.rect(facade, shade(clay, -48), (x-3, cap+28, 6, 16))
        block(pg, facade, (x-8, cap+42, 16, 5), shade(clay, 20))


def _dune_wing(pg, slot, job, size, cols, sign):
    from .character_attire import mix
    from .civic_art import shade
    from .shop_signs import plaque
    w, h = size
    sprite = dune_plate(pg, slot)
    sw, sh = sprite.get_size()
    wall = pg.transform.average_color(sprite, (0, 2*sh//3, sw, sh//3), consider_alpha=True)
    clay = mix((200, 140, 85), wall, .6)
    facade = pg.Surface(size, pg.SRCALPHA)
    # A chamfered four-cell cottage still has a two-cell main elevation.
    if cols == 1 or 3*w < h or 2*h < w:
        # A shallow return meets a taller, painted elevation below the eaves.
        # Keep it low and omit the freestanding crenellated towers on houses.
        if cols == 1 and job not in ("watchtower","barracks","guardhouse","prison","castle"):
            base = max(1, min(h, round(w*.92)))
            pg.draw.rect(facade, (68,39,29), (0,h-base,w,base))
            pg.draw.rect(facade, shade(clay,-20), (0,h-base+2,w,max(1,base-5)))
            pg.draw.rect(facade, shade(clay,19), (0,h-base+2,w,3))
            for j in range(h-base+10,h-4,8):
                pg.draw.line(facade,shade(clay,-34),(0,j),(w-1,j))
        else:
            _adobe_annex(pg, facade, clay)
    else:
        # A low parapet only shows through clear space beside narrow towers.
        # Keep the whole elevation intact, with doors supplied by the plan.
        base = min(72, h//3)
        _adobe_annex(pg, facade.subsurface((0, h-base, w, base)), clay)
        facade.blit(pg.transform.scale(sprite, size), (0, 0))
    if sign is not None:
        edge = min(52, w//cols-3, h//3)
        if edge > 4:
            center = round(w*(sign+.5)/cols)
            facade.blit(pg.transform.scale(plaque(pg, job), (edge, edge)),
                        (center-edge//2, h-min(h//2, 80)))
    return facade


@lru_cache(maxsize=12)
def plate(pg, style, slot):
    path = PACKAGE_ROOT / "assets/atlases" / f"regional_{STYLES.index(style)}.png"
    sheet = pg.image.load(str(path))
    rect = pg.Rect(slot % 2 * 128, slot // 2 * 128, 128, 128)
    sprite = sheet.subsurface(rect)
    return sprite.subsurface(sprite.get_bounding_rect(min_alpha=32))


def wing(pg, style, job, size, cols, doors, sign, *, uid="", windows=None):
    """Use intact doorless elevations or compose older painted buildings in bays."""
    from .shop_signs import plaque
    from .portal_art import CANVAS
    if style not in STYLES or job in CANVAS or job == "log_cabin":
        return None
    if style == "dune_court":
        slot = dune_slot(job, uid)
        if windows is not None and slot is not None:
            from .window_light import dune_windows
            dune_windows(pg, windows, slot, cols)
        return None if slot is None else _dune_wing(pg, slot, job, size, cols, sign)
    # A one-cell return is a lean-to. Scaling a whole gable here leaves
    # transparent roof margins on both faces, producing detached towers.
    if cols <= 1 and not doors:
        from .modular_facade import _shingles, SLATE, WOOD, block
        w,h = size
        face = pg.Surface(size, pg.SRCALPHA)
        top = h//3
        for y in range(top,h,8):
            block(pg,face,(0,y,w,min(8,h-y)),WOOD[(y//8)%3])
        _shingles(pg,face,(0,top//2,w,top),SLATE,len(style))
        return face
    slot = (0 if job in HOMES else
            2 if job in ("shrine","mayoral_manor","market","archive","watchhouse","barracks") else 1)
    w, h = size
    source = plate(pg, style, slot)
    sw, sh = source.get_size()
    # Keep the roof intact. Reuse only the window and masonry bays below
    # its eaves. Door leaves, signs and their hit regions remain plan-owned.
    cut = round(sh*(.61 if slot == 2 else .55))
    left, right = round(sw*.31), round(sw*.71)
    facade = pg.Surface(size, pg.SRCALPHA)
    eave = min(round(h*.57), max(h//3, h-82))
    if windows is not None:
        from .window_light import gable_windows
        gable_windows(pg, windows, style, eave, cols, doors, slot)
    facade.blit(pg.transform.scale(source.subsurface((0,0,sw,cut)), (w,eave)), (0,0))
    for column in range(cols):
        x = round(w*column/cols)
        width = round(w*(column+1)/cols)-x
        if width < 1:
            continue
        if column in doors:
            # Trim is painted over this central panel by modular_facade.
            bay = source.subsurface((left-4,cut,4,sh-cut))
        elif column == cols-1:
            bay = source.subsurface((right,cut,sw-right,sh-cut))
        elif column == 0:
            bay = source.subsurface((0,cut,left,sh-cut))
        else:
            bay = source.subsurface((round(sw*.14),cut,left-round(sw*.14),sh-cut))
        facade.blit(pg.transform.scale(bay,(width,h-eave)),(x,eave))
        if sign == column:
            edge = min(width-3,h-eave-6,52)
            if edge > 4:
                facade.blit(pg.transform.scale(plaque(pg,job),(edge,edge)),(x+(width-edge)//2,eave+2))
    return facade
