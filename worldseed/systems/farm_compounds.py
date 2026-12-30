"""Bounded farm geometry projected into the authoritative settlement plan.

The service court is outside the growing area. Crop rotations share one outer
fence and a walking lane, rather than becoming separate fenced postage stamps.
This module owns no persistent crops, goods, buildings or terrain.
"""
from __future__ import annotations

from dataclasses import dataclass


FARM_SIZES = {
    "homestead": (18, 16), "hamlet": (28, 30), "village": (40, 34),
    "town": (50, 42), "city": (60, 50),
}


def terrain_crop_ids(env, registry=None):
    """Shared suitability for the physical plan and new-town starting seeds."""
    if env is None:
        pool = ("core:turnip", "core:barley")
    elif env.wetness >= 68:
        pool = ("core:beans", "core:cabbage", "core:pumpkin", "core:wheat")
    elif env.soil_fertility >= 67:
        pool = ("core:wheat", "core:corn", "core:beans", "core:pumpkin")
    elif env.wetness <= 30:
        pool = ("core:barley", "core:onion", "core:flax", "core:corn")
    else:
        pool = ("core:turnip", "core:carrot", "core:wheat", "core:beans")
    available = set(getattr(registry, "crops", {})) if registry is not None else set(pool)
    return [crop for crop in pool if crop in available][:4]


def starting_farm_seeds(stocks, crop_ids, registry):
    """Allocate existing initial seed capital; never reseed a living settlement."""
    seeds = [registry.crops[crop].seed_item for crop in crop_ids if crop in registry.crops]
    if not seeds:
        return
    capital = stocks.pop("core:wheat_seed", 0) + stocks.pop("core:turnip_seed", 0)
    amount, remainder = divmod(capital, len(seeds))
    for index, seed in enumerate(seeds):
        stocks[seed] = stocks.get(seed, 0) + amount + int(index < remainder)


def endow_farm(town, env, registry):
    """Scale the existing founding grant before any packs or fields draw on it."""
    from .settlement_planner import settlement_rank_for_population
    rank = settlement_rank_for_population(town.founding_population)
    target = {"homestead": 20, "hamlet": 84, "village": 248, "town": 428, "city": 696}[rank]
    potential = 60 + env.soil_fertility // 2 + town.founding_prosperity // 5
    seeds = [registry.crops[c].seed_item for c in terrain_crop_ids(env,registry)]
    if not seeds:
        return
    budget = max(0, target * potential // 100 - sum(town.stocks.get(s,0) for s in seeds))
    each, extra = divmod(budget, len(seeds))
    for i, seed in enumerate(seeds):
        town.stocks[seed] = town.stocks.get(seed,0) + each + int(i < extra)


@dataclass(frozen=True)
class FarmCompound:
    fields: tuple[tuple[tuple[int, int], ...], ...]
    extent: frozenset[tuple[int, int]]
    lane: tuple[tuple[int, int], ...]
    court: frozenset[tuple[int, int]]
    gate: tuple[int, int]
    service_center: tuple[int, int]

    @property
    def reserved(self):
        return self.extent | self.court


def farm_compound(gate: tuple[int, int], away: tuple[int, int], rank: str,
                  crop_count: int = 4, *, connected: bool = False) -> FarmCompound:
    """A chamfered field with contiguous crop blocks and a separate barn court.

    ``away`` is a cardinal direction away from town. Coordinates and crop slots
    are stable and do not depend on iteration order or another RNG domain.
    """
    width, depth = FARM_SIZES[rank]
    ax, ay = away
    if abs(ax) + abs(ay) != 1:
        raise ValueError("Farm orientation must be cardinal")
    crop_count = max(1, min(4, int(crop_count)))
    side = (-ay, ax)

    def project(u, v):
        return gate[0] + side[0]*u + ax*v, gate[1] + side[1]*u + ay*v

    if connected:
        # Opposite banks of the service lane are always separate parcels,
        # even when the same crop is grown on both sides.
        crop_count = max(2, crop_count)
    blocks = [set() for _ in range(crop_count)]
    extent = set()
    half = width // 2
    for v in range(depth):
        # Clip only the corners, retaining a broad, single natural compound.
        inset = max(0, 3-min(v, depth-1-v))
        for u in range(-half+inset, width-half-inset):
            cell = project(u, v)
            extent.add(cell)
            if u == 0 and v < depth-1:
                continue
            block = (int(u >= 0) + 2*int(v >= depth//2)) % crop_count
            if connected and crop_count == 3 and u >= 0:
                block = 1
            blocks[block].add(cell)
    lane = tuple(project(0, v) for v in range(-2, depth-1))
    court = frozenset(project(u, v) for v in range(-15, -2) for u in range(3, 18))
    return FarmCompound(
        tuple(tuple(sorted(cells, key=lambda p: (p[1], p[0]))) for cells in blocks),
        frozenset(extent), lane, court, gate, project(10, -9),
    )


def sow_first_rows(state, town, skeleton, physical, registry):
    """Commit a share of actual settlement seed stocks on first activation.

    These are ordinary CropPlots. Harvest, disease, exhaustion and replacement
    use the same rules and stock boundaries as later sowing by named farmers.
    """
    from worldseed.core.coords import WorldPos
    from worldseed.systems.cultivation import in_season, sow
    from worldseed.systems.state import pos_key

    if town.founding_fields_sown or skeleton.plan.version < 15:
        return
    fields = [p for p in skeleton.parcels if p.purpose == "field"]
    owned = {s.uid: s.entrance for s in skeleton.structures if s.function == "farm_field"
             and s.entrance and not s.destroyed}
    for parcel in fields:
        crop = registry.crops.get(parcel.crop_id)
        gate = next((owned[uid] for uid in parcel.structure_ids if uid in owned), None)
        if not gate or not crop or not in_season(crop, state.clock_minute):
            continue
        stock = town.stocks.get(crop.seed_item, 0)
        if skeleton.plan.version >= 19:
            if town.property_owners.get(parcel.uid) == "player":
                continue
            # Leave seed in the market for the next shift. Small garden
            # parcels fill before broad, fertile estates run out of space.
            coverage = min(90, 45 + parcel.fertility // 3 + town.founding_prosperity // 8)
            remaining = min(len(parcel.cells) * coverage // 100, stock - max(1,stock//8))
        else:
            remaining = min(8, stock//3)
        if remaining <= 0:
            continue
        # Place the first rows close to the lane, leaving room for workers.
        gx, gy = gate
        for x,y in sorted(parcel.cells, key=lambda p: (abs(p[0]-gx)+abs(p[1]-gy), p)):
            pos = WorldPos(x,y,0)
            key = pos_key(x,y,0)
            if (physical.field_at(pos) is not parcel or key in state.crops or key in state.soils
                    or key in getattr(state, "channels", ())
                    or key in state.structures or key in state.containers):
                continue
            town.stocks[crop.seed_item] -= 1
            sow(state, crop, pos, state.clock_minute, field=parcel if skeleton.plan.version >= 19 else None)
            remaining -= 1
            if remaining == 0:
                break
    town.founding_fields_sown = True
