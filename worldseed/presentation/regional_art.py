"""PixelLab's regional sheets supply three elevations and a market canopy."""
from functools import lru_cache
from worldseed.config import PACKAGE_ROOT
from worldseed.systems.settlement_regions import STYLES


@lru_cache(maxsize=12)
def plate(pg, style, slot):
    path = PACKAGE_ROOT / "assets/atlases" / f"regional_{STYLES.index(style)}.png"
    sheet = pg.image.load(str(path))
    rect = pg.Rect(slot % 2 * 128, slot // 2 * 128, 128, 128)
    sprite = sheet.subsurface(rect)
    return sprite.subsurface(sprite.get_bounding_rect(min_alpha=32))


def wing(pg, style, job, size, cols, doors, sign):
    """Compose in bays, never stamp a painted entrance beside the real one."""
    from .shop_signs import plaque
    from .portal_art import CANVAS
    if style not in STYLES or job in CANVAS or job == "log_cabin":
        return None
    slot = (0 if job in ("house","cottage","residence","outskirt_camp") else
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
