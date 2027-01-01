"""Small fittings follow the same posed joints as the clothes below them."""
from .character_attire import INK, BRASS, WOOL, HIDE, FABRIC, ramp
from .character_tailoring import band as seam, mid
from .field_gear import swatch
from .material_finishes import color as finish_color


def details(f):
    g, draw, image = f.gear, f.pg.draw, f.image

    def color(slot, fallback):
        if material := f.look.material(slot):
            return finish_color(material, fallback)
        return swatch(f.pg,g[slot],fallback)

    def band(a, b, color, width):
        draw.line(image, INK, a, b, width+2)
        draw.line(image, color, a, b, width)
        draw.line(image, tuple(min(255, v+44) for v in color), a, b)

    x,y = f.neck
    if g.get('neck'):
        cloth = color('neck', (172, 32, 39))
        sign = -1 if f.x > 0 else 1
        band((x-7,y+2), (x+7,y+3), cloth, 5)
        for u, length in ((3, 13), (6, 16)):
            a = (x+u*sign,y+3)
            b = (x+(u+1)*sign,y+length)
            band(a, b, cloth, 3)
            seam(f, a, b, .76, 1, BRASS)
            draw.line(image, BRASS, b, (b[0], b[1]+2))
    if g.get('necklace'):
        for dx in range(-6,7,2):
            draw.circle(image, color("necklace",WOOL), (x+dx,y+8-abs(dx)), 1)
        draw.circle(image, BRASS, (x,y+9), 2)
    if g.get('earrings'):
        for side in (-1,1):
            draw.circle(image, color("earrings",(253,154,70)), (f.chin[0]+side*6,f.chin[1]-4), 2, 1)
    if g.get('abdomen'):
        x,y=f.hip
        band((x-7,y-7),(x+7,y-6),color("abdomen",HIDE),5)
        draw.rect(image,BRASS,(x-2,y-9,5,5),1)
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
    for side,prefix in ((-1,'right_'),(1,'left_')):
        hand=f.grips[side]
        if g.get(prefix+'arm'):
            a = f.elbows[side]
            b = mid(a, hand, .74)
            cloth = ramp(color(prefix+"arm", WOOL))
            band(a, b, cloth[3], 5)
            for t in (.12, .42, .72):
                seam(f, a, b, t, 2, cloth[1])
                seam(f, a, b, t+.1, 2, cloth[5])
            seam(f, a, b, .88, 3, HIDE, 2)
        if g.get(prefix+'hand'):
            a = f.elbows[side]
            leather = ramp(color(prefix+"hand", HIDE))
            band(mid(a, hand, .6), hand, leather[2], 5)
            seam(f, a, hand, .63, 3, BRASS)
            draw.circle(image, INK, hand, 4)
            draw.circle(image, leather[3], hand, 3)
            thumb = side if f.y < 0 else -side
            draw.circle(image, leather[2], (hand[0]+thumb*3, hand[1]), 2)
            for dx in (-2, 0, 2):
                draw.line(image, leather[5], (hand[0]+dx,hand[1]-1), (hand[0]+dx,hand[1]))
        if g.get(prefix+'ring'):
            draw.circle(image,INK,hand,2)
            draw.circle(image,color(prefix+"ring",(255,232,165)),hand,1)
        if side in f.shins:
            knee,ankle,toe=f.shins[side]
            if g.get(prefix+'leg'):
                plate = ramp(color(prefix+"leg", FABRIC['core:shin_guard']))
                f.bone(knee, ankle, 4, 3, plate)
                draw.circle(image, INK, knee, 5)
                draw.circle(image, plate[3], knee, 4)
                draw.line(image, plate[1], (knee[0], knee[1]-3), ankle, 3)
                draw.line(image, plate[4], (knee[0]-1, knee[1]-3), (ankle[0]-1, ankle[1]))
                for t in (.35, .8):
                    seam(f, knee, ankle, t, 3, plate[1], 2)
                    draw.circle(image, BRASS, mid(knee, ankle, t), 1)
