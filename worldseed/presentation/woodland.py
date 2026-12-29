"""Anchor and separate the approved tree sprites without changing their pixels on disk."""
from functools import lru_cache

from worldseed.systems.tree_forms import TRUNK_RADII, tree_form
from .visuals import VisualRegistry

# Root sockets and bark masks in the original 104 x 112 canvases. The mask
# separates solid bark from swaying, seasonally tinted, fadeable foliage.
_PROFILES = {
    "oak": (
        ((49, 103), ((25,111),(36,96),(39,79),(28,57),(43,64),(49,76),(70,53),(57,80),(58,96),(72,111))),
        ((54, 105), ((20,111),(42,96),(42,83),(27,60),(51,74),(70,62),(66,94),(85,111))),
        ((34, 102), ((9,111),(25,94),(29,77),(24,60),(35,70),(60,53),(42,79),(44,93),(59,111))),
    ),
    "pine": (
        ((51, 106), ((45,111),(48,89),(51,45),(54,89),(58,111))),
        ((52, 102), ((37,111),(47,90),(52,54),(57,90),(66,111))),
        ((53, 103), ((40,111),(49,90),(52,54),(57,92),(66,111))),
    ),
    "willow": (
        ((51, 100), ((31,111),(46,87),(52,79),(46,59),(55,61),(59,78),(55,86),(72,111))),
        ((52, 100), ((32,111),(47,88),(43,63),(58,63),(57,88),(70,111))),
        ((55, 100), ((27,111),(48,85),(44,65),(54,68),(73,41),(60,71),(62,85),(82,111))),
    ),
    "birch": (
        ((52, 110), ((37,111),(47,99),(48,71),(31,54),(51,65),(72,41),(55,72),(56,99),(64,111))),
        ((52, 110), ((32,111),(46,100),(47,81),(29,59),(51,73),(75,52),(56,82),(59,101),(73,111))),
        ((54, 110), ((30,111),(45,101),(45,88),(22,51),(50,79),(82,42),(62,85),(63,102),(72,111))),
    ),
}


def anchor(fid, cell):
    species = fid.removeprefix("core:").removesuffix("_tree")
    (x, y), _ = _PROFILES[species][tree_form(fid, *cell)]
    return x/104, y/112


def material_key(fid, cell, channel):
    species = fid.removeprefix("core:").removesuffix("_tree")
    if fid in TRUNK_RADII and channel != "shadow":
        return f"{species}:{tree_form(fid, *cell)}"
    return species


@lru_cache(maxsize=1)
def _catalog():
    return VisualRegistry.load_default()


@lru_cache(maxsize=12)
def _parts(pg, species, index):
    catalog = _catalog()
    ref = catalog.ref("resources", f"core:{species}_tree")
    source = pg.image.load(str(catalog.resolve(ref, index)))
    mask = pg.Surface(source.get_size(), pg.SRCALPHA)
    pg.draw.polygon(mask, (255,255,255,255), _PROFILES[species][index][1])
    bark, crown = source.copy(), source.copy()
    bark.blit(mask, (0,0), special_flags=pg.BLEND_RGBA_MULT)
    crown.blit(mask, (0,0), special_flags=pg.BLEND_RGBA_SUB)
    return bark, crown


def layer_surface(pg, key, layer, season):
    species, _, index = key.partition(":")
    bark, crown = _parts(pg, species, int(index))
    if layer == "trunk":
        return bark
    if season == "summer":
        return crown
    # Preserve the source alpha silhouette in all seasons.
    tinted = crown.copy()
    multiply, add = {
        "spring": ((224,255,224), (6,16,4)),
        "autumn": ((255,155,110), (34,5,0)),
        "winter": ((145,155,178), (35,43,54)),
    }[season]
    if species == "pine":
        # Evergreens retain green needles under the cooler winter light.
        multiply, add = {
            "spring": ((245,255,240), (5,12,2)),
            "autumn": ((255,240,215), (9,5,0)),
            "winter": ((195,213,240), (21,26,28)),
        }[season]
    tinted.fill(multiply, special_flags=pg.BLEND_RGB_MULT)
    tinted.fill(add, special_flags=pg.BLEND_RGB_ADD)
    return tinted
