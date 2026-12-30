"""Reference for the Blood field cycle. All quantities live on CropPlot or SoilState."""
from __future__ import annotations

from .cultivation import stage_index, water_capacity


def demand(crop, stage):
    """Hourly transpiration and six-hour N/P/K uptake by development stage."""
    if stage == 4:
        return 0, 0, 0, 0
    return (crop.water_use + (stage >= 2), crop.nitrogen,
            crop.phosphorus + (stage == 1), crop.potassium + (stage == 3))


def grow(plot, crop, soil, rain, good_temp, in_season, hours, end_hour):
    """Replay at most the same 24 hourly weather samples retained by EnvironmentSystem."""
    if plot.mature:
        return
    target = max(1, crop.growth_hours * 4)
    moisture, health = plot.moisture, plot.health
    reserve = soil.root_water if soil else 0
    capacity = water_capacity(soil.organic) if soil else 0
    deep = soil.subsoil_water if soil else 0
    depth = soil.subsoil_capacity if soil else 0
    # Unknown weather in a long offline block cannot create water or a harvest.
    # Apply dry-down once. Recovery resumes in the sampled part of the block.
    gap = hours - len(rain)
    if gap:
        loss = gap * demand(crop, stage_index(plot.growth, target, False))[0]
        draw = min(reserve, max(0, loss + 35 - moisture))
        reserve -= draw
        uptake = min(deep, max(0, loss + 35 - moisture - draw))
        deep -= uptake
        draw += uptake
        moisture = max(0, moisture + draw - loss)
        if moisture < 15 or not good_temp:
            health = max(0, health - gap // 3)
    for i, shower in enumerate(rain, end_hour - len(rain) + 1):
        stage = stage_index(plot.growth, target, False)
        use, n, p, k = demand(crop, stage)
        wet = moisture + shower * 3
        surplus = reserve + max(0, wet - 100)
        if depth and surplus > capacity:
            deep = min(depth, deep + surplus - capacity)
        reserve = min(capacity, surplus)
        moisture = min(100, wet) - use
        draw = min(reserve, max(0, 35 - moisture))
        reserve -= draw
        if deep and moisture + draw < 35:
            uptake = min(deep, 35 - moisture - draw)
            deep -= uptake
            draw += uptake
        moisture = max(0, moisture + draw)
        if moisture < 15 or not good_temp:
            health = max(0, health - (6 if stage == 3 else 4))
        elif moisture > 90:
            health = max(0, health - 1)
        else:
            health = min(100, health + 1)
        nutrients = 0
        if i % 6 == 0 and in_season and good_temp:
            if moisture >= 25:
                plot.weeds = min(100, plot.weeds + (9 if stage < 2 else 4))
            if stage >= 2:
                plot.vermin = min(20, plot.vermin + 1 + int(plot.weeds >= 35))
            health = max(0, health - plot.weeds // 30 - plot.vermin // 4)
        if soil:
            if i % 6 == 0:
                if in_season:
                    # Active, established legume roots fix nitrogen in moist soil.
                    fixed = 2 if (crop.disease_family == "legume" and stage and health >= 50
                                  and good_temp and moisture >= 10) else 0
                    soil.nitrogen = min(100, max(0, soil.nitrogen + fixed - n))
                    soil.phosphorus = max(0, soil.phosphorus - p)
                    soil.potassium = max(0, soil.potassium - k)
                plot.disease = min(100, max(plot.disease, soil.disease_pressure) + (moisture > 88))
                if plot.disease > 35:
                    health = max(0, health - plot.disease // 25)
                if health <= 0:
                    soil.disease_pressure = min(100, soil.disease_pressure + 8)
            nutrients = min(soil.nitrogen, soil.phosphorus, soil.potassium)
            if i % 6 == 0 and nutrients < 40:
                health = max(0, health - (4 if nutrients < 20 else 2))
        if health and good_temp and in_season and moisture >= 10:
            gain = max(1, health // 25 + min(3, nutrients // 25))
            if moisture < 25 or moisture > 90:
                gain = max(1, gain // 2)
            plot.growth = min(target, plot.growth + gain)
            if plot.growth == target:
                plot.mature = True
                break
    plot.moisture, plot.health = moisture, health
    if soil:
        soil.root_water = reserve
        soil.subsoil_water = deep


def rest(soil):
    """Fallow ground mineralizes crop residues and loses host-specific pressure."""
    soil.disease_pressure = max(0, soil.disease_pressure - 2)
    soil.root_water = max(0, soil.root_water - 2)
    if soil.organic > 10 and min(soil.nitrogen, soil.phosphorus, soil.potassium) < 70:
        soil.nitrogen += min(2, max(0, 70 - soil.nitrogen))
        soil.phosphorus += int(soil.phosphorus < 70)
        soil.potassium += int(soil.potassium < 70)
        soil.organic -= 1
