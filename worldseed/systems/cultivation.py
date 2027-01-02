"""Crop rules shared by household fields and player gardens."""
from __future__ import annotations

from worldseed.core.clock import GameClock
from worldseed.systems.state import CropPlot, SoilState, pos_key


def in_season(crop, minute: int) -> bool:
    return GameClock(minute).season in crop.seasons


def growth_percent(crop, plot) -> int:
    if plot.mature:
        return 100
    return min(99, 100 * plot.growth // max(1, crop.growth_hours * 4))


STAGES = ("Sown", "Sprout", "Growing", "Flowering", "Ripe")


def growth_stage(crop, plot) -> int:
    return stage_index(plot.growth, crop.growth_hours * 4, plot.mature)


def stage_index(growth, target, mature):
    if mature:
        return 4
    pct = 100 * growth // max(1, target)
    return 0 if pct < 12 else 1 if pct < 35 else 2 if pct < 70 else 3


def water_capacity(organic):
    return 10 + min(100, max(0, organic)) // 2


def irrigate_plot(state, plot, amount):
    """Apply a paid watering. Route surplus through adjacent planted furrows, then bank it."""
    def fill(bed, water, target):
        used = min(water, max(0, target - bed.moisture))
        bed.moisture += used
        return water - used

    rest = fill(plot, amount, 85)
    spill = rest
    if rest:
        adjacent = (state.crops.get(pos_key(plot.x + dx, plot.y + dy, plot.z))
                    for dx, dy in ((0, -1), (-1, 0), (1, 0), (0, 1)))
        dry = (bed for bed in adjacent if bed and not bed.mature and bed.moisture < 55)
        for bed in sorted(dry, key=lambda b: (b.moisture, b.y, b.x)):
            rest = fill(bed, rest, 55)
            if not rest:
                break
    soil = state.soils.get(pos_key(plot.x, plot.y, plot.z))
    bank = min(rest, max(0, water_capacity(soil.organic) - soil.root_water)) if soil else 0
    if bank:
        soil.root_water += bank
    return spill - rest, bank


def _survey_soil(soil, parcel):
    """Initialize nutrients and water once. Replanting never refills the aquifer."""
    fertility = max(0, min(100, parcel.fertility))
    wetness = max(0, min(100, parcel.wetness))
    soil.nitrogen = 40 + 3 * fertility // 5
    soil.phosphorus = 50 + fertility // 2
    soil.potassium = 45 + fertility // 2
    soil.organic = 20 + 4 * fertility // 5
    soil.root_water = min(water_capacity(soil.organic), wetness)
    soil.subsoil_capacity = 90 + 3 * fertility // 2
    soil.subsoil_water = min(soil.subsoil_capacity, wetness * 3)


def sow(state, crop, pos, minute: int, *, crops=None, field=None) -> CropPlot:
    """Called after the actor has paid one seed for an available plot."""
    key = pos_key(pos.x, pos.y, pos.z)
    soil = state.soils.get(key)
    if soil is None:
        soil = state.soils[key] = SoilState(pos.x, pos.y, pos.z)
        if field is not None:
            _survey_soil(soil, field)
    previous = crops.get(soil.last_crop_id) if crops else None
    repeat = soil.last_crop_id == crop.id
    related = previous and previous.disease_family == crop.disease_family
    if previous and not related:
        soil.disease_pressure = max(0, soil.disease_pressure - 8)
    disease = min(70, soil.disease_pressure + (18 if repeat else 9 if related else 0))
    plot = CropPlot(crop.id, pos.x, pos.y, pos.z, minute, disease=disease)
    state.crops[key] = plot
    return plot


def yield_factor(plot, soil) -> int:
    nutrients = min(soil.nitrogen, soil.phosphorus, soil.potassium) if soil else 100
    potential = (plot.health + nutrients + max(0, 100 - plot.disease)) // 3
    return max(20, min(120, potential - plot.weeds // 5 - plot.vermin))


def clear_bed(plot, action):
    if action == "weed" and plot.weeds:
        plot.weeds = 0
    elif action == "trap" and plot.vermin:
        plot.vermin = 0
    else:
        return False
    return True


def yield_counts(state, plot, base: int, skill: int = 0) -> tuple[int, int]:
    """Preview the exact quantities before changing soil or removing the plant."""
    soil = state.soils.get(pos_key(plot.x, plot.y, plot.z))
    amount = max(1, base * yield_factor(plot, soil) // 100) + max(0, skill) // 4
    return amount, max(1, amount // 2)


def reap(state, plot, base: int, skill: int = 0) -> tuple[int, int]:
    """Remove one ripe plot and return its produce and replanting seed."""
    key = pos_key(plot.x, plot.y, plot.z)
    soil = state.soils.get(key)
    counts = yield_counts(state, plot, base, skill)
    if soil:
        soil.last_crop_id = plot.crop_id
        soil.disease_pressure = min(100, soil.disease_pressure + (12 if plot.disease else 5))
        soil.organic = min(100, soil.organic + 2 + plot.health // 25)
    del state.crops[key]
    return counts
