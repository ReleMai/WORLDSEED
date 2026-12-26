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


def sow(state, crop, pos, minute: int) -> CropPlot:
    """Called after the actor has paid one seed for an available plot."""
    key = pos_key(pos.x, pos.y, pos.z)
    soil = state.soils.setdefault(key, SoilState(pos.x, pos.y, pos.z))
    disease = min(70, soil.disease_pressure + (18 if soil.last_crop_id == crop.id else 0))
    plot = CropPlot(crop.id, pos.x, pos.y, pos.z, minute, disease=disease)
    state.crops[key] = plot
    return plot


def yield_factor(plot, soil) -> int:
    nutrients = min(soil.nitrogen, soil.phosphorus, soil.potassium) if soil else 100
    return max(20, min(120, (plot.health + nutrients + max(0, 100 - plot.disease)) // 3))


def reap(state, plot, base: int, skill: int = 0) -> tuple[int, int]:
    """Remove one ripe plot and return its produce and replanting seed."""
    key = pos_key(plot.x, plot.y, plot.z)
    soil = state.soils.get(key)
    amount = max(1, base * yield_factor(plot, soil) // 100) + max(0, skill) // 4
    if soil:
        soil.last_crop_id = plot.crop_id
        soil.disease_pressure = min(100, soil.disease_pressure + (12 if plot.disease else 5))
    del state.crops[key]
    return amount, max(1, amount // 2)
