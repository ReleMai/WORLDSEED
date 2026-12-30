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
    "core:linen_shirt": WOOL, "core:felt_cap": (63,117,100),
    "core:canvas_trousers": (89,86,81), "core:hide_shoe": (146,87,49),
    "core:woven_scarf": (169,65,45), "core:leather_sash": HIDE,
    "core:forearm_wrap": WOOL, "core:leather_glove": HIDE, "core:shin_guard": (102,54,31),
    "core:walking_boot": (82,48,31), "core:bone_ring": WOOL,
    "core:bead_necklace": WOOL, "core:copper_hoops": (245,149,73),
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
    "core:watch_mail": (118,139,166), "core:marshal_plate": (142,120,79),
    "core:gaoler_coat": (66,58,82), "core:rook_mail": (89,88,98),
    "core:patched_jerkin": (128,83,56), "core:trail_mantle": (88,112,67),
    "core:counting_vest": (41,106,102), "core:alder_robe": (103,57,128),
    "core:stores_apron": (141,83,43),
}

MAIL = ('core:iron_lamellar_vest','core:watch_mail','core:marshal_plate','core:rook_mail')


def mix(a, b, amount):
    return tuple(round(x + (y-x)*amount) for x, y in zip(a, b))


def ramp(color):
    return (INK, mix(color, INK, .71), mix(color, INK, .4), color,
            mix(color, (255, 222, 171), .37), mix(color, (255, 244, 216), .71))


class Half:
    """Art coordinates run from centre seam (0) to outside edge (31)."""
    def __init__(self, pg, surface, right):
        self.pg = pg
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


@lru_cache(maxsize=1)
def _visuals():
    return VisualRegistry.load_default()


@lru_cache(maxsize=48)
def held_art(pg, iid, shield, detail=1):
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
        # Field-kit weapons, including swords, are authored tip up-right.
        image = pg.transform.rotate(image.copy(), 56)
        image = image.subsurface(image.get_bounding_rect()).copy()
        h = 18 if "knife" in iid else 39 if "spear" in iid or "rod" in iid else 29
        size = (min(19, max(3, round(h * image.get_width() / max(1, image.get_height())))), h)
    return pg.transform.smoothscale(image, (size[0]*detail,size[1]*detail))
