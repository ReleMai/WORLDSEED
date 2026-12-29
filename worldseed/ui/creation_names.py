"""Suggestions only. Rerolling a name never touches the world seed."""
import secrets

WORLD_ROOTS = (
    "Alder", "Amber", "Ash", "Autumn", "Briar", "Black", "Bright", "Brine",
    "Copper", "Dawn", "Deep", "Dusk", "Ember", "Ever", "Frost", "Gold",
    "Gull", "Hazel", "High", "Iron", "Long", "Mist", "Moon", "Moss",
    "North", "Oak", "Red", "Silver", "Stone", "Thorn", "West", "Willow",
)
WORLD_ENDINGS = (
    "bank", "barrow", "bloom", "bourne", "bridge", "brook", "cliff", "coast",
    "crest", "dale", "deep", "fall", "fell", "field", "ford", "gate",
    "glen", "haven", "hearth", "hold", "land", "light", "march", "mere",
    "moor", "reach", "ridge", "shore", "vale", "watch", "water", "wood",
)
GIVEN_NAMES = (
    "Aila", "Arden", "Ari", "Asha", "Bram", "Brinna", "Callan", "Cerys",
    "Dara", "Edric", "Eira", "Elian", "Enna", "Fenn", "Galen", "Gilda",
    "Hale", "Iona", "Ivar", "Jory", "Kest", "Leif", "Linn", "Mara",
    "Niall", "Nola", "Oren", "Perrin", "Rhea", "Rowan", "Sable", "Silas",
    "Tamsin", "Tess", "Torren", "Ula", "Vale", "Vera", "Wren", "Yara",
)
FAMILY_NAMES = (
    "Alder", "Ashdown", "Barley", "Beck", "Bell", "Briar", "Brook", "Carver",
    "Clay", "Cooper", "Dale", "Ember", "Fallow", "Fisher", "Flint", "Frost",
    "Harker", "Hill", "Locke", "Marl", "Moss", "Nettle", "Pike", "Reed",
    "Rook", "Sedge", "Vale", "Ward", "Weaver", "Wells", "Wick", "Wood",
)


def suggestion(field, current=''):
    if field == 'world':
        roots, endings, join = WORLD_ROOTS, WORLD_ENDINGS, ''
    elif field == 'player':
        roots, endings, join = GIVEN_NAMES, FAMILY_NAMES, ' '
    else:
        raise ValueError(field)
    first = secrets.choice(roots)
    return first + join + secrets.choice(tuple(
        last for last in endings if last.casefold() != first.casefold() and first + join + last != current
    ))
