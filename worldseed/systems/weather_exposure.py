"""Surface exposure derived from deterministic climate, time and existing cover.

Rain is the total precipitation in 0..10. Snow is its frozen share. A weather
sample never creates terrain, records a footprint or changes the simulation.
"""
from __future__ import annotations

from worldseed.systems.state import pos_key

Q = 65535


def surface_conditions(slot, climate, current, recent):
    """Resolve daylight, cooling, drainage and fog within a two-hour slot."""
    # Midpoints keep the 12-hour fronts and the sample cache on the same clock.
    day, block = divmod(slot, 12)
    hour = block * 2 + 1
    humidity = current["humidity"]
    wind = current["wind_speed"]
    rain = current["rain"]
    cloud = current["cloud_cover"]
    land = int(getattr(climate, "continentality", Q // 2))
    # Peak warmth is delayed until mid-afternoon and mid-summer. Inland
    # regions lose heat faster than coasts. Cloud reduces the daily swing.
    summer = 30 - abs((day - 45 + 60) % 120 - 60)
    seasonal = round(summer * (3 + 7 * land // Q) / 30)
    since_peak = abs((hour - 15 + 12) % 24 - 12)
    daily = round((6 - since_peak) * (3 + 4 * land // Q) * (140 - cloud) / 840)
    current["temp_delta"] += seasonal + daily
    temperature = -25 + int(getattr(climate, "mean_temperature", Q // 2)) * 65 // Q
    temperature += current["temp_delta"]
    current["temp_c"] = temperature
    current["snow"] = rain if temperature <= 0 else 0

    # Integrate recent precipitation with a bounded memory. Strong sun,
    # dry air and a breeze shorten the drying time, cool humid air extends it.
    sun = max(0, 6 - abs(hour - 13)) * (100 - cloud) // 100
    drying = min(12, (100 - humidity) // 20 + wind // 25 + sun + max(0, temperature) // 12)
    retained = sum(amount * max(0, weight - drying * age // 4)
                   for age, (amount, weight) in enumerate(zip(recent, (12, 9, 6, 4, 2))))
    current["wetness"] = min(100, retained)
    if rain:
        current["humidity"] = max(humidity, min(100, 82 + rain * 3))
        if current["snow"] and current["kind"] != "storm":
            current["kind"] = "snow"
        if current["snow"] >= 3:
            current["visibility"] = min(6, current["visibility"])
        return

    # Mist builds over cooling damp ground overnight and dissipates in the
    # morning sun. A windy front can disperse even a saturated fog bank.
    cooling = max(0, 7 - abs(hour - 5))
    sea = int(getattr(climate, "maritime_influence", 0)) * 100 // Q
    prevailing = int(getattr(climate, "wind_strength", 0)) * 100 // Q
    # In calm fronts, cooling decouples near-surface air from prevailing wind.
    lull = max(0, prevailing - wind)
    mixing = max(6, wind - 4 * lull * cooling // 7)
    # Air stays moist after showers even if the ground has drained.
    residual = min(48, 8 * sum(recent[1:]))
    sky = (50 - cloud) * cooling // 28
    moisture = (humidity - 60) * 3 // 4 + sea // 10 + residual
    fog = max(0, moisture + cooling * 7 + sky - mixing - sun * 12)
    if current["fog"]:
        fog = max(fog, current["fog"] - max(0, hour - 7) * 14)
    current["fog"] = min(90, fog) if fog >= 12 else 0
    if current["fog"] >= 35:
        current["kind"] = "fog"
    elif current["kind"] == "fog":
        current["kind"] = "cloudy" if cloud >= 58 else "clear"
    current["visibility"] = 4 if fog >= 65 else 6 if fog >= 35 else 8


def precipitation_blocked(state, cell):
    """Whether rain can reach the actual cell, independent of the viewer."""
    if cell[2] != 0:
        return True
    roof = getattr(state, "roofs", {}).get(pos_key(*cell))
    return bool(roof is not None and roof.condition > 0)


def fire_damped(state, cell, weather):
    """An exposed station loses its usable flame in driving precipitation."""
    rain = weather.get("rain", 0)
    downpour = rain >= 4 or (rain >= 2 and weather.get("wetness", 0) >= 85)
    return downpour and not precipitation_blocked(state, cell)


def fire_spread_chance(intensity, weather, dx, dy):
    chance = min(40, intensity // 3)
    if weather.get("rain", 0) >= 4:
        return 0
    wetness = max(weather.get("wetness", 0), weather.get("rain", 0) * 14)
    normal = max(-1024, min(1024, dx * weather.get("wind_dx", 0) + dy * weather.get("wind_dy", 0)))
    gust = normal * weather.get("wind_speed", 0) // 2048
    return min(55, max(0, chance * (100 - wetness) * (100 + gust) // 10000))
