"""Small fittings follow the same posed joints as the clothes below them."""
from .character_attire import INK, BRASS, WOOL, HIDE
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
        band((x-6,y),(x+6,y+1),color('neck',(154,52,41)),5)
        band((x+4,y+2),(x+6,y+9),(170,55,36),3)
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
            band(f.elbows[side],tuple((a+3*b)//4 for a,b in zip(f.elbows[side],hand)), color(prefix+"arm", WOOL), 4)
        if g.get(prefix+'hand'):
            draw.circle(image,INK,hand,4)
            draw.circle(image,color(prefix+"hand",HIDE),hand,3)
            draw.line(image,BRASS,(hand[0]-2,hand[1]-1),(hand[0]+1,hand[1]-1))
        if g.get(prefix+'ring'):
            draw.circle(image,INK,hand,2)
            draw.circle(image,color(prefix+"ring",(255,232,165)),hand,1)
        if side in f.shins:
            knee,ankle,toe=f.shins[side]
            if g.get(prefix+'leg'):
                band(knee,ankle,color(prefix+"leg",(146,78,44)),5)
                draw.circle(image,BRASS,knee,2)
