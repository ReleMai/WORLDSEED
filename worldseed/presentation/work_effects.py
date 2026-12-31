"""Read-only work sparks, chips, leaves, dust and splashes on the shared rig."""
from functools import lru_cache
from pathlib import Path

SPRITES = Path(__file__).resolve().parents[1] / "assets" / "sprites" / "freight"

CHIPS = ((111, 56, 23), (246, 187, 102))
SPLASH = ((63, 140, 171), (204, 251, 255))
SPARKS = ((250, 112, 39), (255, 240, 152))
LEAVES = ((48, 107, 48), (197, 213, 77))
DUST = ((132, 93, 60), (234, 204, 157))
FAMILIES = {**dict.fromkeys(("chop", "build", "salvage"), CHIPS),
            **dict.fromkeys(("mine", "craft", "cut", "handcraft"), SPARKS),
            **dict.fromkeys(("gather", "plant"), LEAVES),
            **dict.fromkeys(("water", "fish", "net", "spear", "handfish"), SPLASH),
            **dict.fromkeys(("till", "work", "carry"), DUST)}


def contact(pg, surface, pose):
    phase = pose.phase
    if phase < 0:
        return
    dx, dy = pose.dx, pose.dy
    x = 48 + dx * 24
    y = 63 + dy * 9
    if pose.action == "cook":
        for i in range(3):
            age = (phase + i*3) % 8
            pg.draw.circle(surface, (242, 232, 209, 188-15*age),
                           (x + (i-1)*6 + (age//2)%2*2, y-age*3), 1+age//3, 1)
        return
    colors = FAMILIES.get(pose.action)
    if not colors or phase < 4:
        return
    age = phase - 4
    if pose.action in ("gather", "water", "plant", "till", "carry"):
        y = 75 + dy * 7
    for i, drift in enumerate((-4, -2, 2, 4)):
        # Short ballistic arc. Surface ownership stays inside model_surface's
        # cache fill, so particles cannot accumulate on a reused base sprite.
        sx = x + drift*(age+1) + dx*age
        sy = y + age*age - (age+1)*(5+i%3)
        radius = 2 if age < 2 else 1
        pg.draw.circle(surface, colors[0], (sx,sy), radius+1)
        pg.draw.circle(surface, colors[1], (sx,sy-1), radius)


@lru_cache(maxsize=12)
def _art(pg, kind):
    sprite = pg.image.load(str(SPRITES / f"{kind}.png"))
    return sprite.subsurface(sprite.get_bounding_rect()).copy()


def cart_surface(pg, look):
    """Draw one view of the actual loaded slots with travel-synchronized bounce."""
    dx, dy = look.pose.dx, look.pose.dy
    body = _art(pg, "cart_side" if dx else "cart")
    canvas = pg.Surface((96, 96), pg.SRCALPHA)
    bob = -2 if look.pose.phase in (1, 5) else 0
    body = pg.transform.scale(body, (90, min(78, round(90*body.get_height()/body.get_width()))))
    rect = body.get_rect(midbottom=(48, 95+bob))
    canvas.blit(body, rect)
    for i, kind in enumerate(look.freight):
        parcel = _art(pg, kind)
        n = 29 if len(look.freight) == 1 else 21
        height = min(30, max(12, round(n*parcel.get_height()/parcel.get_width())))
        parcel = pg.transform.scale(parcel, (n, height))
        x = 36 if len(look.freight) == 1 else 23 + i%3*15
        y = rect.top + 23 + (i%3)*5 - i//3*13
        canvas.blit(parcel, parcel.get_rect(midbottom=(x,y)))
    return pg.transform.flip(canvas, True, False) if dx < 0 or (not dx and dy < 0) else canvas
