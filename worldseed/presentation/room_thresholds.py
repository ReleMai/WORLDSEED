"""One timber threshold plate per orientation and physical lock state."""
from functools import lru_cache


@lru_cache(maxsize=96)
def signed_leaf(pg,kind,index,label):
    from .trade_art import frame
    sprite = frame(pg,kind,index)
    if not label or not pg.font.get_init():
        return sprite
    title = pg.font.Font(None,23 if len(label)>4 else 26).render(label,True,(255,226,147))
    sign = title.get_rect().inflate(18,8)
    sign.width = max(34,sign.width)
    image = pg.Surface((max(sign.width,sprite.get_width()),sprite.get_height()+10),pg.SRCALPHA)
    footprint = sprite.get_rect(midbottom=image.get_rect().midbottom)
    if index == 3:
        footprint.left = 0
    elif index == 1:
        footprint.right = image.get_width()
    image.blit(sprite,footprint)
    sign.midtop = image.get_rect().midtop
    pg.draw.rect(image,(49,25,15),sign,border_radius=4)
    pg.draw.rect(image,(220,170,92),sign.inflate(-4,-4),2,border_radius=3)
    image.blit(title,title.get_rect(center=sign.center))
    return image


@lru_cache(maxsize=96)
def _gate_source(pg,kind,index,label):
    art = signed_leaf(pg,kind,index,label)
    return f"core:room_leaf:{kind}:{index}:{label}",1,pg.image.tobytes(art,"RGBA"),*art.get_size()


def gate_art(pg,sill,scale,eye,locked,opened,label,exit_side=None):
    x,y,r,b=sill
    horizontal = r-x>b-y
    index = 0 if horizontal else (3 if eye[0]>(x+r)/2 else 1)
    if exit_side:
        index = {(0,-1):0,(0,1):2,(-1,0):3,(1,0):1}[exit_side]
    kind = "door_latched" if locked else "doorway" if opened else "door_closed"
    source = _gate_source(pg,kind,index,label)
    height = scale*(2.3 if label else 2.0)
    width = height*source[-2]/source[-1]
    mid = (x+r)/2
    if horizontal:
        bottom = (b+y)/2 + (height if eye[1]>(y+b)/2 else 0.)
    else:
        bottom = (b+y)/2+scale*.75
        mid += (width/2+.03*scale)*(1 if eye[0]>(x+r)/2 else -1)
        if exit_side:
            bottom += .55*scale
    if exit_side:
        # The sill lies inside the perimeter to keep the old floor chevrons
        # visible. An upright jamb meets the inside edge of that perimeter.
        mid += exit_side[0]*.48*scale
        bottom += exit_side[1]*.48*scale
    return source,(mid-width/2,bottom-height,mid+width/2,bottom)


@lru_cache(maxsize=4)
def sweepings(pg,variant):
    """Broken stalks, toasted crumbs and flour flecks. No pickup ID."""
    flecks = pg.Surface((50,23),pg.SRCALPHA)
    for i in range(24):
        x = 3+(i*7+13*variant)%43
        y = 3+(i*i*3+variant*i)%16
        if i%6 == 0:
            pg.draw.line(flecks,(116,66,28),(x-3,y+1),(x+3,y-2),2)
            pg.draw.line(flecks,(236,183,83),(x-3,y),(x+3,y-3))
        else:
            pg.draw.circle(flecks,((240,212,169,155) if i%3 else (109,54,17)),(x,y),1+i%2)
    return f"core:flour_dust:{variant}",1,pg.image.tobytes(flecks,"RGBA"),*flecks.get_size()
