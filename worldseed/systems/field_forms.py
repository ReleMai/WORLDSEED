"""Cell-stable field forms. Only boulders have a solid footprint."""
from functools import lru_cache

from worldseed.core.rng import hash_u64

# Bounds inside the cell in the same order as the three boulder forms.
# Ground contact excludes the top of the rock and the transparent margins.
BOULDER_BOUNDS = (
    (.13, .26, .87, .78),
    (.13, .22, .87, .78),
    (.12, .32, .88, .77),
)


@lru_cache(maxsize=8192)
def field_variant(content_id, x, y, z):
    return hash_u64(b"worldseed", "field-form-v1", content_id, x, y, z) % 3
