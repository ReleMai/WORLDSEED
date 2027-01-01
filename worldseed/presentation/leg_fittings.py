"""Leg landmarks for the painted gait, shared by trousers, shoes and guards."""
from functools import lru_cache
from math import hypot

from .character_attire import BRASS, FABRIC, INK, WOOL, ramp
from .field_gear import swatch
from .material_finishes import color


def _centre(pg, layer, y, left, fallback):
    """Follow the outside edges where crossing legs share a silhouette."""
    strip = layer.subsurface((0, y, layer.get_width(), 1))
    runs = [r for r in pg.mask.from_surface(strip, 40).get_bounding_rects() if r.w >= 3]
    if not runs:
        return fallback
    span = runs[0 if left else -1]
    if len(runs) == 1 and span.w > 10:
        return span.left + 4 if left else span.right - 5
    return span.centerx


@lru_cache(maxsize=144)
def leg_axes(pg, sex, col, row):
    """Read the cuff and calf from this frame, including the lifted foot."""
    from .player_sprites import DIRECTIONS, _source, joints
    pants = _source(pg, sex, col, row, 'bottoms')
    boots = _source(pg, sex, col, row, 'shoes')
    _, feet = joints(pg, sex, col, row)
    dx, _ = DIRECTIONS[col]
    axes = []
    for i, foot in enumerate(feet):
        left = foot.centerx < feet[1-i].centerx
        # At a crossing both footprints can share a box. Sample the cuff
        # over the instep so the high boot never drags the planted one up.
        heel = foot.centerx - 3*dx
        cuff = boots.subsurface((heel-2, 0, 5, 96)).get_bounding_rect()
        y = min(86, cuff.top + 5) if cuff else foot.bottom - 10
        x = _centre(pg, boots, y-2, left, heel)
        ankle = round((x*2 + heel)/3), y
        knee = _centre(pg, pants, y-14, left, heel), y-14
        axes.append((knee, ankle))
    return tuple(axes)


def _axis(knee, ankle):
    """Local coordinates along the shin and across it, in native pixels."""
    dx, dy = ankle[0]-knee[0], ankle[1]-knee[1]
    length = max(1, hypot(dx, dy))

    def at(t, across=0):
        return (round(knee[0]+t*dx+across*dy/length),
                round(knee[1]+t*dy-across*dx/length))
    return at


def _clip(pg, image, source):
    mask = source.copy()
    mask.fill('white', special_flags=pg.BLEND_RGB_MAX)
    image.blit(mask, (0, 0), special_flags=pg.BLEND_RGBA_MIN)


def crossing_boot(pg, layer, sex, col, row, side):
    """Cut around the front instep where the two painted shoes touch."""
    from .player_sprites import DIRECTIONS
    axes = leg_axes(pg, sex, col, row)
    dx, _ = DIRECTIONS[col]
    near = int(dx < 0) if dx else int(axes[1][1][1] > axes[0][1][1])
    knee, (x, y) = axes[near]
    stencil = pg.Surface(layer.get_size(), pg.SRCALPHA)
    inside, outside = ('white', (0, 0, 0, 0)) if side == near else ((0, 0, 0, 0), 'white')
    stencil.fill(outside)
    pg.draw.line(stencil, inside, knee, (x, y+7), 10)
    pg.draw.line(stencil, inside, (x, y+6), (x+9*dx, y+8), 8)
    image = layer.copy()
    image.blit(stencil, (0, 0), special_flags=pg.BLEND_RGBA_MULT)
    return image


def tailor_legs(pg, source, item, material, sex, col, row):
    if item not in FABRIC:
        return source
    p = ramp(color(material, FABRIC[item]))
    image = source.copy()
    for knee, ankle in leg_axes(pg, sex, col, row):
        at = _axis(knee, ankle)
        def seam(t, tint, width=1, radius=3):
            pg.draw.line(image, tint, at(t, -radius), at(t, radius), width)

        if item == 'core:layered_winter_trousers':
            seam(.47, p[1], 6)
            seam(.47, WOOL, 4)
            for u in (-2, 0, 2):
                pg.draw.line(image, (245, 224, 187), at(.39, u), at(.5, u))
        elif item == 'core:canvas_trousers':
            seam(.56, p[2], 3)
            seam(.5, p[4])
        elif item == 'core:leather_leggings':
            pg.draw.circle(image, p[1], knee, 4)
            pg.draw.circle(image, p[3], knee, 3)
            seam(-.12, p[4], radius=2)
        elif item == 'core:reinforced_gaiters':
            pg.draw.line(image, p[2], knee, at(.81), 6)
            pg.draw.line(image, p[3], at(.05, -1), at(.78, -1), 2)
            for t in (.12, .56):
                seam(t, p[1], 2)
                pg.draw.circle(image, BRASS, at(t, 1), 1)
        elif item in ('core:hide_shoe', 'core:walking_boot'):
            seam(.83, p[4])
            for t in (1, 1.16):
                pg.draw.line(image, p[4], at(t, -2), at(t+.08, 2))
                pg.draw.line(image, p[2], at(t+.08, -2), at(t, 2))
    _clip(pg, image, source)
    return image


def shin_guard(pg, image, item, material, knee, ankle):
    p = ramp(color(material, swatch(pg, item, FABRIC['core:shin_guard'])))
    at = _axis(knee, ankle)
    outline = [at(0, -4), at(0, 4), at(.9, 3), at(1), at(.9, -3)]
    pg.draw.polygon(image, p[2], outline)
    pg.draw.polygon(image, INK, outline, 1)
    pg.draw.circle(image, INK, knee, 4)
    pg.draw.circle(image, p[3], knee, 3)
    pg.draw.line(image, p[3], knee, at(.84), 3)
    pg.draw.line(image, p[4], at(-.1, -1), at(.8, -1))
    for t in (.27, .73):
        pg.draw.line(image, p[1], at(t, -3), at(t, 3), 2)
        pg.draw.circle(image, BRASS, at(t, 1), 1)


def walking_guards(f):
    if not (f.gear.get('right_leg') or f.gear.get('left_leg')):
        return
    axes = leg_axes(f.pg, f.art.sex, f.art.col, f.art.row)
    layer = f.pg.Surface(f.image.get_size(), f.pg.SRCALPHA)
    far, near = f.sides
    for side in (far, near):
        slot = 'right_leg' if side < 0 else 'left_leg'
        if item := f.gear.get(slot):
            shin_guard(f.pg, layer, item, f.look.material(slot), *axes[side > 0])
            if side == far and f.x:
                # At a crossing it is the near trouser leg, not the guard
                # on the hidden calf, that occupies the overlap.
                knee, ankle = axes[near > 0]
                f.pg.draw.line(layer, (0, 0, 0, 0), knee, ankle, 8)
                f.pg.draw.circle(layer, (0, 0, 0, 0), knee, 4)
    _clip(f.pg, layer, f.image)
    f.image.blit(layer, (0, 0))
