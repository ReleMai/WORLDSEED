"""The point and its finish travel with the stack, including spent shafts."""
from collections import Counter
from dataclasses import replace

STANDARD = "core:wood_arrow"  # Existing saves and bows use this ID for stone arrows.
_HEADS = {
    "arrow": {},
    "poisoned_arrow": {"wind": 9, "pain": 5},
    "flame_arrow": {"force": 3, "panic": 6},
    "tar_dipped_arrow": {"wind": 4, "break": 3, "stagger": 1},
    "bodkin_arrow": {"pierce": 6, "damage_armor": 3},
    "blunt_arrow": {"stagger": 2, "stun": 4, "arrest": 4},
}
_POINTS = {
    "stone": {},
    "crude_metal": {"force": 1},
    "copper": {"force": 1, "aim": 2},
    "bronze": {"force": 2, "aim": 2},
    "iron": {"force": 2, "pierce": 2},
    "steel": {"force": 3, "pierce": 2},
}
BASES = {STANDARD if head == "arrow" else "core:" + head: head for head in _HEADS}
STACKS = {iid: (head, "stone") for iid, head in BASES.items()}
STACKS.update({f"core:{tier}_{head}": (head, tier)
               for head in _HEADS for tier in _POINTS if tier != "stone"})


def product(iid, preference):
    if iid in BASES and preference in _POINTS and preference != "stone":
        return f"core:{preference}_{BASES[iid]}"
    return iid


def valid_selection(iid):
    # A preference can outlast the last shot. It never grants ammunition.
    return isinstance(iid, str) and (not iid or iid in STACKS)


def loaded(state, weapon):
    """Keep the registry immutable and leave slings and thrown weapons alone."""
    iid = getattr(state, "player_arrow", "")
    if (not iid or getattr(weapon, "ammo_item", None) != STANDARD or iid == STANDARD
            or not valid_selection(iid)):
        return weapon
    kind = "blunt" if STACKS[iid][0] == "blunt_arrow" else weapon.damage_type
    return replace(weapon, ammo_item=iid, damage_type=kind)


def effects(weapon):
    """Only a loaded weapon supplies bonuses. NPCs use their own weapon data."""
    iid = getattr(weapon, "ammo_item", None)
    mods = Counter()
    if iid in STACKS:
        head, point = STACKS[iid]
        mods.update(_HEADS[head])
        mods.update(_POINTS[point])
    return mods
