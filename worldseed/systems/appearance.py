"""Stable cosmetic choices. A tunic dye grants no item or protection."""
from __future__ import annotations

APPEARANCE_CHOICES = {
    "skin": ("sand", "peach", "olive", "honey", "sienna", "bronze", "umber", "ebony"),
    "hair": ("swept", "crop", "waves", "coils", "bob", "braid", "long", "topknot", "bald"),
    "hair_color": ("chestnut", "raven", "walnut", "copper", "auburn", "gold", "flax", "ash", "silver"),
    "eyes": ("hazel", "brown", "jade", "ocean", "grey", "amber"),
    "tunic": ("linen", "pine", "indigo", "wine", "ochre", "plum", "teal", "slate"),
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
    return {key: choices[index % len(choices)] for key, choices in APPEARANCE_CHOICES.items()}


def valid_appearance(value) -> bool:
    return (isinstance(value, dict) and value.keys() == APPEARANCE_CHOICES.keys()
            and all(value[key] in choices for key, choices in APPEARANCE_CHOICES.items()))
