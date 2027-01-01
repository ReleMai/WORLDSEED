"""Stitch item-specific details onto isolated actor layers at native resolution."""
from .character_attire import BRASS, FABRIC, HIDE, INK, WOOL, ramp
from .material_finishes import color

OXBLOOD = (111, 44, 31)
LINEN = (245, 224, 187)
INDIGO = (35, 56, 94)
CHESTS = frozenset((
    'core:marshal_plate', 'core:iron_lamellar_vest', 'core:hardened_leather_cuirass',
    'core:quilted_jerkin', 'core:patched_jerkin', 'core:layered_paper_coat',
    'core:sailcloth_travel_coat', 'core:pasture_winter_coat', 'core:leather_vest',
))


def breast(pg, image, item, p, at, w, dx, dy):
    """The same pattern runs on a flat walking cell and a bent action spine."""
    front = round(dx * (w - 2) * (.72 if dy else 1))

    def seam(tone, *points, width=1):
        pg.draw.lines(image, tone, False, [at(*pt) for pt in points], width)

    def panel(tone, *points):
        pts = [at(*pt) for pt in points]
        pg.draw.polygon(image, tone, pts)
        pg.draw.polygon(image, p[1], pts, 1)

    if item == 'core:marshal_plate':
        # A single domed breast, with an articulated skirt below the strap.
        panel(p[2], (-w, 6), (-5, 3), (0, 6), (5, 3), (w, 6), (w-2, 16),
              (0, 21), (2-w, 16))
        ridge = front if dy > 0 else -front // 2
        pg.draw.polygon(image, p[3], [at(1-w, 7), at(-5, 4), at(ridge, 8),
                                      at(ridge, 19), at(3-w, 15)])
        if dy > 0:
            seam(p[5], (2-w, 10), (3-w, 7), (-4, 6), (-2, 7))
            seam(p[4], (2-w, 13), (ridge, 18), (w-2, 13))
            seam(BRASS, (1-w, 5), (ridge, 8), (w-1, 5))
            seam(p[5], (ridge, 9), (ridge, 17))
        else:
            seam(p[4], (2-w, 9), (ridge, 12), (w-2, 9))
            seam(p[2], (2-w, 11), (ridge, 14), (w-2, 11))
            for side in (-1, 1):
                seam(p[1], (side*(w-2), 5), (side*(w-4), 11))
                image.set_at(at(side*(w-4), 10), BRASS)
        for y in (25, 28):
            seam(p[1], (-w, y), (0, y+2), (w, y), width=3)
            seam(p[4], (-w, y-1), (0, y+1), (w, y-1))
        seam(INK, (1-w, 21), (0, 22), (w-1, 21), width=4)
        seam(OXBLOOD, (1-w, 21), (0, 22), (w-1, 21), width=2)
        if dy > 0:
            pg.draw.rect(image, BRASS, (*at(front-2, 20), 5, 4), 1)
    elif item == 'core:iron_lamellar_vest':
        # Stagger short courses over a rounded rib cage. The far edge
        # recedes in shadow instead of reading as a flat sheet of tiles.
        for row, y in enumerate((6, 10, 14, 18, 22, 26)):
            for x in range(-w - 2*(row % 2), w, 4):
                lo, hi = max(-w, x), min(w, x+4)
                if hi - lo < 2:
                    continue
                h = y + 2 - (abs(x+2)*2//w)
                shade = int(x >= w//3 or x+2 < -w*.65)
                panel(p[3-shade], (lo, h), (hi, h), (hi, h+3), (lo, h+4))
                seam(p[4-shade], (lo+1, h+2), (hi-1, h+2))
                image.set_at(at(lo+1, h+1), OXBLOOD)
                image.set_at(at(hi-1, h+1), p[5-shade])
        for side in (-1, 1):
            seam(OXBLOOD, (side*(w-2), 3), (side*(w-3), 9), width=3)
            image.set_at(at(side*(w-3), 8), BRASS)
    elif item == 'core:hardened_leather_cuirass':
        for s in (-1, 1):
            panel(p[3], (0, 8), (s*(w-1), 5), (s*(w-2), 14), (0, 19))
            seam(p[4], (s, 16), (s*(w-4), 13), (s*(w-3), 8))
            for y in (9, 13, 17, 21):
                image.set_at(at(s*(w-2), y), BRASS)
        for y in (19, 23):
            seam(p[1], (2-w, y), (0, y+3), (w-2, y), width=2)
            seam(p[4], (2-w, y-1), (0, y+2), (w-2, y-1))
    elif item == 'core:leather_vest':
        seam(p[1], (1-w, 4), (front, 12), (w-1, 4), width=2)
        seam(p[1], (front, 12), (front, 24), width=3)
        if dy >= 0:
            for y in (13, 17, 21):
                seam(BRASS, (front-2, y), (front+2, y))
                image.set_at(at(front-2, y-1), LINEN)
    elif item == 'core:quilted_jerkin':
        for y in (7, 13, 19):
            for x in range(3-w, w-1, 6):
                seam(p[1], (x-3, y+3), (x, y), (x+3, y+3), (x, y+6), (x-3, y+3))
                seam(p[4], (x-2, y+3), (x, y+1))
        if dy >= 0:
            for y in (10, 15, 20):
                seam(INK, (front-2, y), (front+2, y), width=2)
    elif item == 'core:patched_jerkin':
        for x, y, tone in ((2-w, 10, (148, 89, 48)), (w-7, 18, (101, 79, 55))):
            panel(tone, (x, y), (x+5, y-1), (x+6, y+6), (x, y+7))
            for offset in (1, 4):
                seam(WOOL, (x+offset, y-1), (x+offset, y+1))
                seam(WOOL, (x+offset, y+5), (x+offset, y+7))
    elif item == 'core:layered_paper_coat':
        for y in (7, 12, 17, 22, 27):
            seam(p[1], (-w, y), (0, y+3), (w, y))
            seam(p[5], (-w, y-1), (0, y+2), (w, y-1))
            for x in range(2-w, w, 5):
                top = y - 2 - (abs(x)*3//w)
                seam(p[2], (x, top), (x, top+4))
                image.set_at(at(x+1, top+1), OXBLOOD)
        if dy > 0:
            seam(OXBLOOD, (3-w, 5), (front, 15), (front, 24), width=2)
    elif item == 'core:sailcloth_travel_coat':
        panel(INDIGO, (-w, 6), (-5, 2), (4, 2), (w, 6), (front, 14))
        seam(LINEN, (1-w, 6), (front, 12), (w-1, 6))
        seam(HIDE, (-w, 21), (w, 21), width=3)
        if dy > 0:
            pg.draw.rect(image, BRASS, (*at(front-2, 19), 5, 5), 1)
    elif item == 'core:pasture_winter_coat':
        for x in range(-w, w+1, 2):
            y = 4 + (w-abs(x))//2
            pg.draw.circle(image, WOOL, at(x, y), 2)
            image.set_at(at(x, y-1), LINEN)
        if dy >= 0:
            for y in (13, 17, 21):
                seam(INK, (front-3, y), (front+3, y), width=2)
                seam(WOOL, (front-2, y), (front+2, y))


_LIMBS = frozenset((
    'core:leather_bracers', 'core:forearm_wrap',
    'core:layered_hunter_bracers', 'core:wool_lined_mitts', 'core:riveted_work_gloves',
    'core:plated_mining_gauntlets', 'core:leather_glove',
))


def _limb(pg, image, item, box, p):
    """Fit cuff seams to the visible arm in this frame."""
    y = box.top
    bottom = box.bottom - 2
    # The fingertips and the cuff can be at opposite ends of the box.
    def center(h):
        strip = image.subsurface((box.left, h-1, box.width, 3))
        return box.left + strip.get_bounding_rect().centerx

    cuff, fingers = center(y+2), center(bottom-1)
    slope = (fingers-cuff)/(bottom-y-3)

    def band(tone, head, width=1):
        x = round(cuff + (head-y-2)*slope)
        rise = round(4*slope)
        pg.draw.line(image, tone, (x-4, head+rise), (x+4, head-rise), width)

    if item == 'core:forearm_wrap':
        for h in range(y+2, bottom, 3):
            band(p[1], h)
            band(p[5], h+1)
        band(HIDE, bottom-1, 2)
    elif item == 'core:wool_lined_mitts':
        band(WOOL, y+3, 4)
        band(LINEN, y+2)
    elif item == 'core:layered_hunter_bracers':
        band((67, 92, 46), y+5, 5)
        for x,h in ((cuff, y+2), (fingers, bottom-1)):
            band(HIDE, h, 2)
            pg.draw.rect(image, BRASS, (x-1, h-1, 3, 3), 1)
    elif item == 'core:leather_glove':
        band(p[1], y+3, 3)
        pg.draw.rect(image, BRASS, (cuff-2, y+2, 4, 3), 1)
        for u in (-2, 0, 2):
            pg.draw.line(image, p[4], (fingers+u, bottom-4), (fingers+u, bottom-2))
    elif item == 'core:leather_bracers':
        band(p[4], y+2, 2)
        for h in (y+4, y+7):
            x = round(cuff + (h-y-2)*slope)
            pg.draw.line(image, p[1], (x-2, h), (x+2, h+2))
            pg.draw.line(image, p[1], (x-2, h+2), (x+2, h))
    elif item == 'core:plated_mining_gauntlets':
        band(OXBLOOD, y+4, 3)
        band(p[5], y+2)
        for u in (-2, 0, 2):
            pg.draw.line(image, HIDE, (fingers+u, bottom-3), (fingers+u, bottom))
            image.set_at((fingers+u, bottom-4), p[5])
    elif item == 'core:riveted_work_gloves':
        for u in (-2, 0, 2):
            pg.draw.circle(image, (208, 212, 221), (fingers+u, bottom-2), 1)


def tailor(pg, source, item, sex, direction, material):
    box = source.get_bounding_rect()
    if not box or item not in FABRIC:
        return source
    dx, dy = direction
    p = ramp(color(material, FABRIC[item]))
    image = source.copy()
    cx, top = box.midtop
    if item in _LIMBS:
        strip = source.subsurface(box)
        parts = pg.mask.from_surface(strip, 40).get_bounding_rects()
        for part in parts:
            if part.height >= 7 and part.width >= 4:
                part.move_ip(box.left, top)
                _limb(pg, image, item, part, p)
    elif item == 'core:bark_lined_forester_hood':
        h = box.bottom-7
        pg.draw.lines(image, HIDE, False, [(box.left, h-2), (cx, h+2), (box.right, h-2)], 2)
        if dy > 0:
            pg.draw.polygon(image, BRASS, [(cx-3, h-1), (cx+2, h), (cx+3, h+3), (cx-2, h+2)])
            pg.draw.line(image, (81, 116, 30), (cx-2, h), (cx+1, h+2))
    elif item == 'core:linen_shirt':
        if dy > 0:
            for y in (top+5, top+8):
                pg.draw.line(image, HIDE, (cx-2+dx*3, y), (cx+2+dx*3, y+2))
                pg.draw.line(image, LINEN, (cx-2+dx*3, y+2), (cx+2+dx*3, y))
        pg.draw.line(image, LINEN, (box.left, box.bottom-3), (box.right, box.bottom-3))
    else:
        return source
    # Retain every gap in a fitted plate, especially when a bent arm crosses it.
    stencil = source.copy()
    stencil.fill((255, 255, 255), special_flags=pg.BLEND_RGB_MAX)
    image.blit(stencil, (0, 0), special_flags=pg.BLEND_RGBA_MIN)
    return image
