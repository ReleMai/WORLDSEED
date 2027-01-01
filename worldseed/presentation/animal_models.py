"""Local wildlife appearance. Each plate has a constant scale and sole line."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from hashlib import blake2b
from pathlib import Path

from .actor_poses import Pose, heading


# Style, coat, pixels per tile. Art is on a common 128 by 96 grid. Scale
# uniformly, including transparent space, so a grazing animal never grows.
PLATES = {
    'horse': ('equid', '9e4f2d', 47), 'mule': ('equid', '845a40', 53),
    'donkey': ('equid', '847e73', 61),
    'chicken': ('bird', 'e3c996', 108), 'turkey': ('bird', '665054', 89),
    'grouse': ('bird', 'a37856', 139), 'mallard': ('bird', '998679', 132),
    'great_blue_heron': ('bird', '788d9d', 61), 'herring_gull': ('bird', 'e3dfcb', 120),
    'rabbit': ('hare', 'ad8769', 139), 'snowshoe_hare': ('hare', 'e1ddcb', 136),
    'cow': ('cattle', 'e5d6b9', 48), 'sheep': ('fleece', 'e3d6b7', 65),
    'pig': ('swine', 'dc8b7b', 63), 'boar': ('swine', '685041', 57),
    'marsh_boar': ('swine', '584f40', 56), 'mountain_goat': ('caprine', 'e2d4b0', 59),
    'elk': ('hart', '976345', 45), 'moose': ('hart', '624235', 39),
    'deer': ('hart', 'b57246', 52), 'pronghorn': ('hart', 'cd8553', 58),
    'brown_bear': ('ursine', '754729', 43), 'wolf': ('hound', '7a8081', 60),
    'red_fox': ('hound', 'cd592c', 81), 'lynx': ('hound', 'bf8850', 73),
    'ash_hound': ('hound', '5d5663', 56), 'badger': ('mustelid', '7b7774', 96),
    'beaver': ('mustelid', '955938', 83), 'river_otter': ('mustelid', '93684a', 81),
    'raccoon': ('mustelid', '89827c', 95), 'muskrat': ('mustelid', '75533c', 120),
    'harbor_seal': ('seal', '8f9190', 58), 'cave_grazer': ('caprine', '768787', 56),
    'cave_stalker': ('hound', '545165', 55), 'cave_crawler': ('crawler', '776079', 73),
    'briar_wight': ('hart', '5d6848', 43),
}


@dataclass(frozen=True, slots=True)
class AnimalLook:
    species: str
    coat: int
    pose: Pose


def coat_variant(uid):
    return blake2b(('coat:'+uid).encode(), digest_size=1).digest()[0] % 4


def animal_look(creature):
    species = creature.species_id.removeprefix('core:')
    if species not in PLATES:
        return None  # continue resolving mods through the visual registry
    variant = coat_variant(creature.uid)
    dx, dy = heading(getattr(creature, 'facing_dx', 0), getattr(creature, 'facing_dy', 1))
    action = {'maul':'pounce', 'foraging':'graze', 'drinking':'graze', 'resting':'sleep','unconscious':'sleep'}.get(
        getattr(creature, 'behavior', ''), 'idle')
    if getattr(creature, 'hp', 1) <= 0:
        action = 'dead'
    return AnimalLook(species, variant, Pose(dx, dy, action))


def animal_size(look):
    scale = PLATES[look.species][2]
    return 128/scale, 96/scale


def carcass_look(species_id):
    species = species_id.removeprefix('core:')
    return AnimalLook(species, 0, Pose(1,0,'dead')) if species in PLATES else None


ATLAS = Path(__file__).resolve().parents[1] / "assets" / "wildlife"
BEARINGS = ((0,1),(1,1),(1,0),(1,-1),(0,-1))


@lru_cache(maxsize=10)
def _plates(pg, species):
    return pg.image.load(str(ATLAS / (species+".png")))


@lru_cache(maxsize=256)
def animal_surface(pg, look):
    """Fixed-size, prelit articulated plates. Left bearings mirror their paired gait."""
    pose = look.pose
    direction = (abs(pose.dx),pose.dy) if pose.dx or pose.dy else (0,1)
    column = {'graze':1, 'sleep':2, 'dead':3}.get(pose.action,0)
    if pose.action=='pounce':
        column = 12 + max(0,min(11,pose.phase))
    elif pose.phase>=0 and pose.action not in ('dead','sleep','graze'):
        column = 4 + pose.phase%8
    image = _plates(pg,look.species).subsurface((column*128,BEARINGS.index(direction)*96,128,96)).copy()
    if look.coat:
        dye = ((255,255,255),(228,211,194),(209,224,238),(194,178,168))[look.coat%4]
        image.fill(dye,special_flags=pg.BLEND_RGB_MULT)
    return pg.transform.flip(image,True,False) if pose.dx<0 else image
