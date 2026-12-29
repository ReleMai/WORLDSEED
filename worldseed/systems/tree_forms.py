"""Stable mature trunk profiles shared by contact, drawing and picking."""
from functools import lru_cache

from worldseed.core.rng import hash_u64

# Indices correspond to the ordered resource variants in visuals.json.
# Dimensions are physical radii in cells, independent of sprite resolution.
TREE_TRUNK_RADIUS = 0.16
TRUNK_RADII = {
    "core:oak_tree": (0.18, 0.20, TREE_TRUNK_RADIUS),
    "core:pine_tree": (0.12, 0.15, 0.14),
    "core:willow_tree": (0.17, 0.15, 0.20),
    "core:birch_tree": (0.11, 0.13, 0.14),
}
MAX_TRUNK_RADIUS = max(TREE_TRUNK_RADIUS, *(max(r) for r in TRUNK_RADII.values()))


@lru_cache(maxsize=4096)
def tree_form(fid, x, y, z):
    """Position, not visit order or season, determines the persistent form."""
    return hash_u64(b"worldseed", "tree-form", fid, x, y, z) % len(TRUNK_RADII[fid])
