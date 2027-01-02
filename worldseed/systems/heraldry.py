"""Faction identities use the established world identity, independent of RNG order."""
from worldseed.core.rng import hash_u64

THEMES = ("Warfare","Research","Farming","Logging","Trading","Fishing","Smithing","Mining",
          "Pottery","Weaving","Vintners","Hunting","Healing","Leatherwork","Guardians",
          "Scribes","Law","Baking")
SEATS = {
    "greenward": (3,11,12), "iron_march": (0,6,7), "granary_compact": (2,10,17),
    "border_march": (0,13,14), "river_league": (4,5,8), "tide_freeholds": (4,5,9),
    "regional_power": (1,15,16),
}


def badge(faction):
    n=hash_u64(b"guilds","banner",faction.uid,faction.culture_id,faction.banner_style)
    choices=SEATS.get(faction.archetype,range(len(THEMES)))
    return choices[(n//12)%len(choices)]*12+n%12
