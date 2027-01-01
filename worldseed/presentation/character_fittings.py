"""Small fittings follow the same posed joints as the clothes below them."""
from .character_attire import INK, BRASS, WOOL, HIDE
from .character_tailoring import band as seam, mid
from .field_gear import swatch
from .material_finishes import color as finish_color


def _color(f, slot, fallback):
    if material := f.look.material(slot):
        return finish_color(material, fallback)
    return swatch(f.pg, f.gear[slot], fallback)


def torso_details(f):
    g, draw, image = f.gear, f.pg.draw, f.image

    def band(a, b, color, width):
        draw.line(image, INK, a, b, width+2)
        draw.line(image, color, a, b, width)
        draw.line(image, tuple(min(255, v+44) for v in color), a, b)

    x,y = f.neck
    if g.get('neck'):
        cloth = _color(f, 'neck', (172, 32, 39))
        sign = -1 if f.x > 0 else 1
        width = 5 if not f.y else 7
        band((x-width,y+3), (x+width,y+4), cloth, 4)
        # Only the rear fold is visible from behind. Both tails stay
        # against the chest as the wearer leans forward into a swing.
        if f.y >= 0:
            for u, length in ((2, 11), (5, 15)):
                a = (x+u*sign,y+4)
                bx, by = mid(f.neck, f.hip, length/27)
                b = (bx+u*sign, by)
                band(a, b, cloth, 3)
                seam(f, a, b, .76, 1, BRASS)
                draw.line(image, BRASS, b, (b[0], b[1]+1))
    if g.get('necklace'):
        bead = _color(f, "necklace", WOOL)
        for dx in range(-5,6,2):
            bx, by = mid(f.neck, f.hip, (9-abs(dx) if f.y >= 0 else 5)/27)
            draw.circle(image, bead, (bx+dx,by), 1)
        if f.y >= 0:
            draw.circle(image, BRASS, mid(f.neck, f.hip, .36), 2)
    if g.get('sidearm'):
        # A work implement occupies the hand until the wearer draws the knife.
        x,y=f.hip
        side=1 if f.x<=0 else -1
        gold=g['sidearm']=='core:gilt_stiletto'
        material = f.look.material('sidearm')
        metal = finish_color(material) if material else BRASS if gold else WOOL
        band((x+5*side,y-10),(x+10*side,y+7),HIDE,3)
        band((x+5*side,y-6),(x+10*side,y-8),metal,1)
        draw.circle(image,metal if gold or material else INK,(x+5*side,y-11),2)


def details(f, palms=None):
    g, draw, image = f.gear, f.pg.draw, f.image

    if g.get('earrings'):
        for side in (-1,1):
            draw.circle(image, _color(f, "earrings",(253,154,70)), (f.chin[0]+side*6,f.chin[1]-4), 2, 1)
    for side,prefix in ((-1,'right_'),(1,'left_')):
        if palms is not None and palms[side > 0] is None:
            continue
        hand=f.grips[side]
        if g.get(prefix+'ring'):
            draw.circle(image,INK,hand,2)
            draw.circle(image,_color(f, prefix+"ring",(255,232,165)),hand,1)
