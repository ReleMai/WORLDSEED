"""Fitting guides registered to the same 96px cells as the walking body."""
from functools import lru_cache

from .character_attire import FABRIC, mix, ramp
from .garment_patterns import breast
from .material_finishes import color
from .player_sprites import DIRECTIONS, _source, dyed


def _stencil(mask):
    return mask.to_surface(setcolor='white', unsetcolor=(0, 0, 0, 0))


@lru_cache(maxsize=144)
def guides(pg, sex, col, row):
    """Use the undyed tunic to distinguish the trunk from a crossing sleeve.

    Both cuts are painted on the same stride. The tunic separates the torso
    (teal) from its ivory sleeves. On the outer vest the lining is green and
    the leather is warm, including the shoulder caps. Keep the guides separate
    from material/skin palettes, which can have exactly those colours in play.
    """
    tunic = _source(pg, sex, col, row, 'hearth_tunic')
    vest = _source(pg, sex, col, row, 'top')
    torso = pg.mask.from_threshold(tunic, (32, 85, 96, 255), (33, 60, 65, 128))
    lining = pg.mask.Mask(vest.get_size())
    shell = pg.mask.Mask(vest.get_size())
    box = vest.get_bounding_rect()
    for y in range(box.top, box.bottom):
        for x in range(box.left, box.right):
            r, g, b, a = vest.get_at((x, y))
            if a == 255:
                if g > r and g > 32:
                    lining.set_at((x, y))
                elif r > b:
                    shell.set_at((x, y))
    torso = torso.overlap_mask(shell, (0, 0))
    return _stencil(torso), _stencil(lining)


def fitted_vest(pg, source, item, sex, col, row, material):
    # The original vest already has fitted leather stitching, fasteners and
    # a turn-specific back. Leave those details intact on the leather vest.
    if item == 'core:leather_vest':
        return source
    stencil, _ = guides(pg, sex, col, row)
    box = source.get_bounding_rect()
    dx, dy = DIRECTIONS[col]
    width = (9 if sex == 'female' else 12) - (2 if dx else 0)
    top = box.top
    # A three-quarter view exposes more of the near shoulder. The seam
    # moves toward the far side, but the shell stays centred on the spine.
    def at(x, y):
        return box.centerx+x, top+round(y*(box.height-3)/31)

    overlay = pg.Surface(source.get_size(), pg.SRCALPHA)
    breast(pg, overlay, item, ramp(color(material, FABRIC[item])), at, width, dx, dy)
    overlay.blit(stencil, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
    result = source.copy()
    result.blit(overlay, (0, 0))
    return result


@lru_cache(maxsize=144)
def cuffs(pg, sex, col, row, dye):
    _, lining = guides(pg, sex, col, row)
    cloth = dyed(pg, sex, col, row, 'top', mix(dye, (24, 23, 32), .35)).copy()
    cloth.blit(lining, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
    return cloth


@lru_cache(maxsize=144)
def coat_skirt(pg, sex, col, row, item):
    """Use the moving split hem of the long tabard below the short top.

    The tabard also has gauntlets near the belt. Protect the exposed hands
    and forearms while keeping the piping, central pleat and split side.
    """
    tabard = _source(pg, sex, col, row, 'watch_mail')
    box = tabard.get_bounding_rect()
    waist = _source(pg, sex, col, row, 'waist').get_bounding_rect()
    arm = pg.mask.from_surface(_source(pg, sex, col, row, 'arms'))
    arm.draw(pg.mask.from_surface(_source(pg, sex, col, row, 'skin')), (0, 0))
    vest = _source(pg, sex, col, row, 'top').get_bounding_rect()
    p = ramp(FABRIC[item])
    hem = pg.Surface(tabard.get_size(), pg.SRCALPHA)
    radius = 14 if sex == 'female' else 16
    for y in range(waist.top, box.bottom):
        for x in range(vest.centerx-radius, vest.centerx+radius+1):
            r, g, b, a = tabard.get_at((x, y))
            if not a or arm.get_at((x, y)):
                continue
            if b > r + 6 and b > g:
                tone = 1 if b < 44 else 2 if b < 65 else 3 if b < 88 else 4
            else:
                tone = 0 if r < 45 else 1 if r < 75 else 2 if r < 130 else 4
            hem.set_at((x, y), p[tone])
    return hem
