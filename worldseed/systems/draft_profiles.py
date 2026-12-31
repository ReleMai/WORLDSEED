"""Stable species codes for ws_husbandry_v1 and the local draft market."""
from typing import NamedTuple


class Team(NamedTuple):
    code: int
    title: str
    hire: int
    max_load_kg: int
    pace_bonus: int
    hunger: int
    thirst: int
    endurance: int
    recovery: int


COW = "core:cow"
HORSE = "core:horse"
MULE = "core:mule"
DONKEY = "core:donkey"

PROFILES = {
    COW:    Team(0, "Ox",          60, 365,  0, 2, 3, 12,  9),
    HORSE:  Team(1, "Draft horse", 95, 310, 22, 3, 4, 12, 11),
    MULE:   Team(2, "Mule",        75, 280,  5, 2, 2, 16, 10),
    DONKEY: Team(3, "Donkey",      35, 175,  1, 1, 2, 18,  8),
}
BY_CODE = {profile.code: profile for profile in PROFILES.values()}
