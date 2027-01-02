"""Stable cosmetic choices. A tunic dye grants no item or protection."""
from __future__ import annotations

_CLASSIC_HAIR = ("swept", "crop", "waves", "coils", "bob", "braid", "long", "topknot", "bald")
APPEARANCE_CHOICES = {
    "skin": ("sand", "peach", "olive", "honey", "sienna", "bronze", "umber", "ebony"),
    "hair": _CLASSIC_HAIR + ("spiked", "receding", "twin_braids", "crest", "crown_braid", "high_curls",
                             "dreadlocks", "braided_bun", "undercut"),
    "hair_color": ("chestnut", "raven", "walnut", "copper", "auburn", "gold", "flax", "ash", "silver"),
    "eyes": ("hazel", "brown", "jade", "ocean", "grey", "amber"),
    "tunic": ("linen", "pine", "indigo", "wine", "ochre", "plum", "teal", "slate"),
    "facial_hair": ("none", "stubble", "sideburns", "moustache", "goatee", "van_dyke",
                    "short_beard", "full_beard", "forked_beard", "braided_beard", "chinstrap", "handlebar"),
    "scar": ("none", "brow", "cheek", "nose_bridge", "claw_marks", "cross_cut"),
}
STARTING_CLOTHES = {
    "wilderness": ("trail_mantle", "pine"),
    "village": ("field_smock", "teal"),
    "potter": ("potter_apron", "teal"),
    "workshop": ("work_apron", "teal"),
    "bandit": ("runner_wrap", "wine"),
    "capital": ("city_doublet", "indigo"),
}
APPEARANCE_COLORS = {
    "sand": (225, 171, 130), "peach": (249, 208, 178), "olive": (204, 170, 111),
    "honey": (207, 137, 84), "sienna": (178, 107, 78), "bronze": (150, 89, 53),
    "umber": (121, 75, 54), "ebony": (88, 51, 42),
    "chestnut": (123, 68, 43), "raven": (39, 37, 47), "walnut": (79, 48, 38),
    "copper": (197, 84, 35), "auburn": (139, 45, 33), "gold": (216, 158, 63),
    "flax": (233, 207, 143), "ash": (156, 138, 115), "silver": (204, 218, 220),
    "hazel": (128, 120, 54), "brown": (102, 54, 26), "jade": (47, 147, 102),
    "ocean": (49, 135, 189), "grey": (138, 161, 161), "amber": (200, 122, 29),
    "linen": (219, 202, 165), "pine": (75, 137, 88), "indigo": (70, 98, 158),
    "wine": (167, 55, 60), "ochre": (212, 149, 49), "plum": (133, 78, 145),
    "teal": (36, 139, 141), "slate": (102, 117, 133),
}


def default_appearance(sprite_index=0) -> dict[str, str]:
    """Keep pre-customization survivors distinct without rerolling a save."""
    index = int(sprite_index or 0) % 10
    look = {key: choices[index % len(choices)] for key, choices in APPEARANCE_CHOICES.items()}
    look.update(hair=_CLASSIC_HAIR[index % len(_CLASSIC_HAIR)], facial_hair="none", scar="none")
    return look


def starting_gear(origin):
    """Single source for the creation preview and one-time worn kit."""
    if origin not in STARTING_CLOTHES:
        return {}
    boot = "core:walking_boot" if origin in {"workshop", "capital", "wilderness"} else "core:hide_shoe"
    gear = {"shirt": "core:linen_shirt", "legs": "core:canvas_trousers",
            "left_foot": boot, "right_foot": boot}
    if origin == "workshop":
        gear.update(body="core:leather_vest", legs="core:leather_leggings")
    elif origin == "bandit":
        gear.update(body="core:patched_jerkin")
    return gear


def starting_appearance(origin, sprite_index=0, choices=None):
    """Fit the scenario's outfit only on fresh starts, beneath any real equipment."""
    look = dict(choices or default_appearance(sprite_index))
    look.pop("clothes", None)
    if origin in STARTING_CLOTHES:
        look["clothes"], dye = STARTING_CLOTHES[origin]
        if not choices:
            look["tunic"] = dye
    return look


def valid_appearance(value) -> bool:
    # Existing five-field saves stay byte-for-byte unchanged on load.
    if not isinstance(value, dict):
        return False
    keys = value.keys() - {"clothes"}
    if keys not in (APPEARANCE_CHOICES.keys(), APPEARANCE_CHOICES.keys() - {"scar", "facial_hair"}):
        return False
    if "clothes" in value and value["clothes"] not in (cut for cut, _ in STARTING_CLOTHES.values()):
        return False
    return all(value[key] in APPEARANCE_CHOICES[key] for key in keys)
