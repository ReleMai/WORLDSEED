"""Close-up portrait lighting and finer facial details for the dialogue canvas.

The identity, age, clothing, marks and palette come from the existing pinned
portrait. This presentation pass is deliberately absent from save generation.
"""
from functools import lru_cache

from .character_attire import mix, INK


@lru_cache(maxsize=1)
def _ground(pg):
    """A painted sunset silhouette behind the sitter, like a miniature."""
    d = pg.draw
    panel = pg.Surface((128,128))
    for y in range(128):
        t = min(1., y/90)
        d.line(panel, mix((22,43,55),(177,155,103),t*t),(0,y),(127,y))
    gold=(202,166,105)
    d.circle(panel,(88,99,87),(64,66),55)
    d.circle(panel,gold,(64,66),54,1)
    d.circle(panel,(116,116,92),(64,66),51)
    d.circle(panel,(130,123,91),(64,66),48)
    for x,y in ((14,19),(108,12),(120,45),(7,55),(27,8),(98,16)):
        d.line(panel,gold,(x-1,y),(x+1,y))
        d.line(panel,gold,(x,y-2),(x,y+2))
    d.polygon(panel,(79,91,85),((0,74),(13,62),(36,82),(94,81),(107,72),(113,75),
                               (127,59),(127,127),(0,127)))
    d.polygon(panel,(51,70,70),((0,78),(29,94),(88,96),(127,73),(127,127),(0,127)))
    for i in range(25):
        x = (i*23)%129
        y = 75 + (i*13)%27
        c = (31,51,54) if i%2 else (39,59,61)
        for h in (8,16,23):
            d.polygon(panel,c,((x,y+h-13),(x-h//3,y+h),(x+h//3,y+h)))
        d.line(panel,c,(x,y+7),(x,128),3)
    d.polygon(panel,(18,36,41),((0,96),(47,114),(100,112),(127,97),(127,127),(0,127)))
    return panel


def _eyes(pg, image, spec, data, skin, shade, iris):
    d = pg.draw
    bone = mix(skin[0],(253,244,210),.8)
    for side in (-1,1):
        cx=65+side*(7+spec.eye_spacing)*2
        y=53+2*spec.eye_height+(spec.asymmetry*2 if side>0 else 0)
        style=data.get('style', spec.eyes.removeprefix('core:'))
        high = 4 if style in ('wide','round') else 1 if style in ('sleepy','heavy_lid','narrow') else 3
        width = data['width']+1
        tilt = data['slant'] + (-1 if style in ('almond','sharp') else 1 if style=='downturned' else 0)
        inner = (cx-side*width,y+1)
        outer = (cx+side*width,y+tilt)
        upper = (inner,(cx-side*3,y-high+1),(cx+side,y-high),(cx+side*4,y-high+1),outer)
        lower = ((cx+side*2,y+3),(cx-side*3,y+2))
        d.polygon(image,bone,upper+lower)
        d.lines(image,mix(skin[2],shade,.5),False,(outer,*lower,inner))
        d.ellipse(image,shade,(cx-3,y-high,7,high+4))
        d.ellipse(image,iris[0],(cx-2,y-high+1,5,high+2))
        d.ellipse(image,mix(iris[1],INK,.72),(cx-1,y-high+1,3,high+1))
        d.line(image,mix(iris[0],bone,.4),(cx+1,y+2),(cx+2,y+1))
        d.lines(image,shade,False,upper,2)
        d.line(image,shade,outer,(outer[0]+side*2,outer[1]-2))
        d.rect(image,(255,247,228),(cx-2,y-1,2,2))


def _light(pg, image):
    d = pg.draw
    rim = pg.Surface((128,128),pg.SRCALPHA)
    for x in range(128):
        t = abs(x-54)/75
        color = (255,195,111,round(41*t)) if x<54 else (15,26,53,round(115*t))
        d.line(rim,color,(x,0),(x,127))
    mask = pg.mask.from_surface(image)
    silhouette = mask.to_surface(setcolor=(255,255,255,255),unsetcolor=(0,0,0,0))
    # Raking edge light catches hair, ears and shoulder seams only.
    for shift, color in ((-3,(24,25,41,118)),(2,(254,204,124,160))):
        edge=mask.copy()
        edge.erase(mask,(shift,1))
        rim.blit(edge.to_surface(setcolor=color,unsetcolor=(0,0,0,0)),(0,0))
    rim.blit(silhouette,(0,0),special_flags=pg.BLEND_RGBA_MULT)
    image.blit(rim,(0,0))


def conversation_subject(spec):
    """Shared transparent, lit bust for dialogue and uniformed portraits."""
    import pygame as pg
    from .character_models import CharacterLook, model_surface
    if isinstance(spec, CharacterLook):
        # Portraits keep visible clothing and clear the weapon from the face.
        from dataclasses import replace
        from .actor_poses import Pose
        gear = tuple(pair for pair in spec.gear if pair[0] not in ('hand','offhand'))
        still = replace(spec,pose=Pose(),gear=gear)
        head = model_surface(pg,still).subsurface((29,0,38,38))
        image = pg.transform.scale(head,(128,128))
        _light(pg,image)
        return image
    from .portraits import _catalog, _draw_portrait
    c = _catalog(spec.version)
    def palette(name):
        return tuple(map(tuple,c['palettes'][name][getattr(spec,name+'_palette')]['colors']))
    skin,iris = palette('skin'),palette('eye')
    shade = mix(skin[3],INK,.57)
    image = pg.transform.scale(_draw_portrait(spec),(128,128))
    _eyes(pg,image,spec,c['parts']['eyes'][spec.eyes],skin,shade,iris)
    nose = c['parts']['nose'][spec.nose]
    tip = (27+spec.eye_height+nose['length'])*2
    pg.draw.line(image,mix(skin[0],(255,226,187),.42),(62,tip-3),(65,tip-3))
    pg.draw.line(image,skin[3],(64,tip+2),(68,tip))
    _light(pg,image)
    return image


@lru_cache(maxsize=96)
def field_portrait(look):
    """Shared release HUD medal, taken from the same dressed model as dialogue."""
    return conversation_portrait(look, 58)


def conversation_portrait(spec, size):
    import pygame as pg
    image = conversation_subject(spec)
    result = _ground(pg).copy()
    result.blit(image,(0,0))
    scale = pg.transform.smoothscale if size<128 else pg.transform.scale
    return scale(result,(size,size))
