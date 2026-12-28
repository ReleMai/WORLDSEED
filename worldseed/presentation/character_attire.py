"""Pixel tailoring on a 64×96 grid. Garments follow the underlying figure."""
from functools import lru_cache

from .visuals import VisualRegistry

INK = (29, 21, 31)
BRASS = (238, 188, 92)
METAL = (120, 145, 159)
HIDE = (135, 70, 37)
WOOL = (224, 204, 166)

# Core equipment colors are keyed by exact item ID, never by inventory order.
FABRIC = {
    "core:leather_vest": HIDE, "core:hardened_leather_cuirass": (95, 53, 40),
    "core:iron_lamellar_vest": METAL, "core:layered_paper_coat": (191, 169, 104),
    "core:pasture_winter_coat": (157, 133, 107), "core:quilted_jerkin": (143, 71, 53),
    "core:sailcloth_travel_coat": WOOL, "core:leather_leggings": (125, 70, 42),
    "core:reinforced_gaiters": (113, 89, 59), "core:layered_winter_trousers": (139, 130, 115),
    "core:layered_hunter_bracers": (109, 105, 62), "core:leather_bracers": HIDE,
    "core:plated_mining_gauntlets": METAL, "core:riveted_work_gloves": (113, 67, 43),
    "core:wool_lined_mitts": (161, 120, 82), "core:leather_hood": HIDE,
    "core:bark_lined_forester_hood": (90, 102, 58), "core:fur_lined_hood": (134, 94, 58),
    "core:crafted_helmet": (135, 125, 117), "core:iron_helmet": (105, 117, 129),
    "core:steel_helmet": (156, 181, 194), "core:layered_paper_cap": (190, 156, 93),
    "core:padded_coif": WOOL, "core:padded_mining_cap": (137, 86, 40),
}


def mix(a, b, amount):
    return tuple(round(x + (y-x)*amount) for x, y in zip(a, b))


def ramp(color):
    return (INK, mix(color, INK, .71), mix(color, INK, .4), color,
            mix(color, (255, 222, 171), .37), mix(color, (255, 244, 216), .71))


class Half:
    """Art coordinates run from centre seam (0) to outside edge (31)."""
    def __init__(self, pg, surface, right):
        self.draw = pg.draw
        self.surface = surface
        self.right = right

    def xy(self, x, y):
        return (32+x if self.right else 31-x), y

    def shape(self, color, *points, border=None):
        pts = [self.xy(*p) for p in points]
        self.draw.polygon(self.surface, color, pts)
        if border:
            self.draw.polygon(self.surface, border, pts, 1)

    def line(self, color, *points):
        self.draw.lines(self.surface, color, False, [self.xy(*p) for p in points])

    def dot(self, color, x, y):
        self.surface.set_at(self.xy(x, y), color)


def _legs(side, female, legs):
    h = 10 if female else 12
    p = ramp(FABRIC.get(legs, (72, 71, 78)))
    b = ramp((101, 52, 34))
    side.shape(p[2], (0, 51), (h, 51), (h+1, 60), (h, 69), (h+1, 74), (h, 84),
               (5, 84), (3, 74), (2, 68), (0, 62), border=INK)
    side.shape(p[3], (3, 59), (h-1, 58), (h-2, 66), (7, 69), (8, 71), (5, 70))
    side.line(p[4], (h-2, 60), (7, 65), (5, 66))
    side.line(p[1], (3, 68), (6, 72), (4, 74))
    side.line(p[3], (h-1, 69), (6, 72), (h, 71))
    if legs:
        side.line(p[4], (h, 58), (h-1, 68))
        side.shape(p[1], (3, 65), (h, 64), (h, 66), (4, 67))
        side.dot(BRASS, h-1, 65)
        if legs == "core:layered_winter_trousers":
            side.line(WOOL, (4, 71), (8, 73), (11, 72))
    if legs == "core:reinforced_gaiters":
        b = p
    side.shape(b[2], (3, 75), (12, 74), (12, 78), (11, 86), (15, 90),
               (15, 93), (12, 94), (6, 94), (4, 92), (5, 86), border=INK)
    side.shape(b[3], (5, 77), (10, 77), (9, 83), (6, 87))
    side.line(b[4], (4, 75), (10, 75), (11, 74))
    side.line(b[1], (4, 79), (10, 77))
    side.line(b[1], (5, 81), (10, 83), (6, 85))
    side.line(b[4], (6, 84), (10, 85))
    side.line(b[3], (6, 90), (10, 88), (13, 90), (8, 90))
    side.line(b[4], (9, 89), (11, 89))
    side.line(b[1], (5, 92), (12, 92), (14, 91))
    side.dot(BRASS, 10, 84)


def _arms(side, female, cloth, skin, hands):
    a = 15 if female else 18
    side.shape(skin[2], (a-2, 38), (a+2, 38), (a+3, 46), (a+2, 53), (a+3, 58),
               (a, 60), (a-3, 57), (a-2, 52), (a-3, 46), border=INK)
    side.line(skin[3], (a+1, 41), (a+1, 48), (a, 52), (a, 58))
    side.line(skin[4], (a, 44), (a, 48))
    side.line(skin[1], (a-2, 56), (a, 55), (a, 57))
    side.shape(cloth[2], (a-8, 28), (a-2, 29), (a+1, 32), (a+3, 41),
               (a+2, 44), (a-3, 43), (a-6, 36), border=INK)
    side.shape(cloth[3], (a-4, 30), (a, 32), (a+1, 38), (a-3, 36))
    side.line(cloth[4], (a-5, 29), (a-1, 31), (a, 34))
    side.line(cloth[1], (a-4, 40), (a+1, 38))
    side.line(cloth[4], (a-3, 41), (a+2, 42))
    if hands:
        p = ramp(FABRIC.get(hands, HIDE))
        side.shape(p[2], (a-3, 43), (a+3, 44), (a+2, 53), (a-2, 52), border=INK)
        side.line(p[4], (a-2, 44), (a+2, 45), (a+1, 50))
        side.line(p[3], (a-1, 46), (a-1, 50))
        for y in (46, 50):
            side.dot(BRASS, a, y)
        if hands not in ("core:leather_bracers", "core:layered_hunter_bracers"):
            side.shape(p[3], (a-2, 52), (a+2, 53), (a+3, 58), (a, 60), (a-3, 57), border=INK)
            side.line(WOOL if hands == "core:wool_lined_mitts" else p[4], (a-2, 53), (a+2, 54))
            side.line(p[1], (a-2, 56), (a+1, 55))


def _tunic(side, female, base, skin, body):
    p = ramp(FABRIC[body]) if body in FABRIC else base
    width, waist = (10, 7) if female else (13, 10)
    coat = body in ("core:sailcloth_travel_coat", "core:pasture_winter_coat", "core:layered_paper_coat")
    hem = 66 if coat else 61 if female else 57
    side.shape(p[2], (0, 26), (6, 26), (width+1, 29), (width, 36), (waist, 46),
               (12, hem-2), (3, hem), (0, hem-5))
    side.line(INK, (5, 26), (width+1, 29), (width, 36), (waist, 46),
              (12, hem-2), (3, hem), (0, hem-5))
    side.shape(p[3], (0, 30), (width-1, 30), (width-2, 37), (waist-4, 43),
               (waist-2, 44), (0, 47))
    side.line(p[4], (5, 29), (width-2, 30), (width-1, 32))
    side.line(p[2], (waist+1, 36), (3, 40), (7, 39))
    side.line(p[4], (waist, 37), (4, 38))
    side.line(p[1], (waist, 41), (3, 44))
    side.shape(p[3], (1, 49), (7, 49), (9, hem-3), (4, hem-2), (1, hem-6))
    side.line(p[4], (4, 51), (5, hem-4))
    side.line(p[1], (0, 49), (0, hem-5))
    side.line(BRASS if coat else p[4], (3, hem-2), (10, hem-3))
    if body:
        side.line(p[1], (0, 32), (0, 46))
        for y in range(36, 46, 3):
            side.dot(BRASS, 1, y)
        if body in ("core:iron_lamellar_vest", "core:hardened_leather_cuirass"):
            for y in (35, 39, 43):
                side.line(p[1], (0, y+1), (waist+1, y-1))
                side.line(p[4], (0, y), (waist, y-2))
                side.dot(BRASS, waist-1, y)
            side.shape(p[2], (6, 27), (width+1, 28), (width+4, 34), (width, 35), border=INK)
            side.line(p[5], (9, 28), (width, 29), (width+2, 32))
        if body == "core:quilted_jerkin":
            for y in (36, 40, 44):
                side.line(p[2], (2, y-2), (6, y+1), (waist, y-2))
    # Neck, folded collar and lacing sit above the base layer.
    side.shape(skin[2], (0, 20), (4, 20), (5, 27), (0, 33))
    side.shape(skin[1], (0, 22), (4, 22), (3, 26), (0, 28))
    side.shape(p[1], (4, 25), (8, 29), (5, 35), (0, 32))
    side.shape(WOOL if body == "core:pasture_winter_coat" else p[4],
               (4, 25), (7, 28), (5, 33), (0, 32))
    side.line(p[5], (5, 26), (2, 30))
    side.line(p[1], (2, 33), (0, 35), (2, 36))
    side.dot(BRASS, 2, 33)
    # Cinch and brass buckle
    side.shape(INK, (0, 46), (waist, 45), (waist+1, 49), (0, 50))
    side.line(HIDE, (0, 48), (waist, 47))
    side.line(BRASS, (0, 46), (2, 46), (2, 49), (0, 49))
    if side.right:
        side.shape(HIDE, (5, 47), (waist+1, 47), (waist+2, 52), (6, 53), border=INK)
        side.dot(BRASS, 7, 49)


def draw_body(pg, surface, look, gear):
    female = look.sex == "female"
    for right in (False, True):
        side = Half(pg, surface, right)
        cloth = ramp(mix(look.tunic, INK, .18) if right else look.tunic)
        skin = ramp(look.skin)
        _legs(side, female, gear.get("legs"))
        _arms(side, female, cloth, skin, gear.get("hands"))
        _tunic(side, female, cloth, skin, gear.get("body"))


@lru_cache(maxsize=1)
def _visuals():
    return VisualRegistry.load_default()


@lru_cache(maxsize=48)
def _held_art(pg, iid, shield):
    visuals = _visuals()
    path = visuals.resolve(visuals.ref("items", iid))
    if not path or not path.is_file():
        return None
    image = pg.image.load(str(path))
    image = image.subsurface(image.get_bounding_rect())
    if shield:
        w = 15 if "buckler" in iid else 25
        size = (w, min(35, round(w * image.get_height() / max(1, image.get_width()))))
    else:
        # Most catalog tools point to upper right, swords point to lower left.
        if "sword" in iid:
            image = pg.transform.rotate(image, 180)
        image = pg.transform.rotate(image, 56)
        image = image.subsurface(image.get_bounding_rect())
        h = 18 if "knife" in iid else 39 if "spear" in iid or "rod" in iid else 29
        size = (min(19, max(3, round(h * image.get_width() / max(1, image.get_height())))), h)
    return pg.transform.smoothscale(image, size)


def draw_held(pg, surface, look, gear):
    for slot in ("hand", "offhand"):
        if slot not in gear:
            continue
        shield = slot == "offhand"
        image = _held_art(pg, gear[slot], shield)
        if image is None:
            continue
        if shield:
            surface.blit(image, image.get_rect(center=(50, 54)))
        else:
            hand = 16 if look.sex == "female" else 13
            grip = surface.subsurface((hand-2, 55, 5, 3)).copy()
            surface.blit(image, image.get_rect(midbottom=(hand-3, 61)))
            surface.blit(grip, (hand-2, 55))
