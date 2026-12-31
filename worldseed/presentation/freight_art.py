"""World and grip art sampled from the same authored cargo sprites."""
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "assets" / "sprites" / "freight"


@lru_cache(maxsize=96)
def sprite(pg, kind, size):
    if kind.startswith("body:"):
        from .animal_models import animal_surface, carcass_look
        look = carcass_look(kind[5:])
        if look:
            source = animal_surface(pg, look)
        else:
            return sprite(pg,"bundle",size)
    else:
        name = kind if kind in ("cart","cart_side","crate","barrel","boulder","bundle") else "crate"
        source = pg.image.load(str(ROOT / (name+".png")))
    area = source.get_bounding_rect()
    scale = size/max(1, area.w, area.h)
    return pg.transform.scale(source.subsurface(area), (max(1,round(area.w*scale)),max(1,round(area.h*scale))))


def _center(figure):
    return (48 + round(19*figure.x),
            46 + round(5*figure.y) - (figure.pose.phase in (1,2,5,6)))


def grasp(figure, side):
    x, y = _center(figure)
    return x + side*round(12*figure.y + 4*abs(figure.x)), y+10-round(side*3*figure.x)


def carry(figure, kind):
    """The torso occludes a load carried away from the camera."""
    from .character_tailoring import fingers
    image = sprite(figure.pg,kind,42 if kind.startswith("body:") else 32)
    figure.image.blit(image, image.get_rect(center=_center(figure)))
    if figure.y >= 0:
        for side in (-1,1):
            grip = grasp(figure,side)
            if side in figure.elbows:
                figure.bone(figure.elbows[side],grip,3,3,figure.skin)
            fingers(figure,grip)
