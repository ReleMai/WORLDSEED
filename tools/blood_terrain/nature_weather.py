"""Resolve all six slots of a physical weather front in one request."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from unittest.mock import patch

from worldseed.core.rng import hash_u64
from worldseed.systems.environment import Q


_KINDS = ("clear", "cloudy", "rain", "storm", "fog", "wind", "snow")


def _token(seed, front, cell):
    token = hash_u64(seed, "weather-v8-dev65-front", front, *cell)
    return (token % 100, (token >> 13) % 37, (token >> 23) % 19, (token >> 29) % 3,
            (token >> 35) % 100, (token >> 42) % 20, (token >> 48) % 21, (token >> 8) % 100)


def _report(values, dx, dy):
    kind, delta, rain, visibility, cloud, storm, humidity, fog, wind, temp, snow, wetness = values
    return dict(kind=_KINDS[kind], temp_delta=delta, wind=wind // 20, rain=rain, visibility=visibility,
                cloud_cover=cloud, storm_intensity=storm, humidity=humidity, fog=fog, wind_dx=dx,
                wind_dy=dy, wind_speed=wind, temp_c=temp, snow=snow, wetness=wetness)


@contextmanager
def weather_batches(native, weather):
    reference = weather._v8_report
    # Store detached scalar words only. The game's sample cache still owns the
    # requested (slot, x, y) reports and returns a new dict to each caller.
    cache = OrderedDict()

    def report(slot, x, y, climate):
        physical = (int(climate.precipitation_potential), int(climate.humidity), int(climate.wind_strength),
                    int(getattr(climate, "continentality", Q // 2)), int(getattr(climate, "mean_temperature", Q // 2)),
                    int(getattr(climate, "maritime_influence", 0)))
        if weather.FRONT_SLOTS != 6 or min(physical) < 0 or max(physical) > Q:
            native.fallback()
            return reference(slot, x, y, climate)
        dx, dy = int(climate.prevailing_wind_dx), int(climate.prevailing_wind_dy)
        front, phase = divmod(slot, 6)
        fronts = max(0, front - 1), front, front + 1
        cells = tuple(((x - dx * f * 6 // 24) // 256, (y - dy * f * 6 // 24) // 256) for f in fronts)
        # These are exactly the integer climate terms used by both the front
        # and surface equations. Nearby tiles can share rain and exposure
        # without rounding a cell coordinate, a wind direction or a result.
        precip, humidity, wind, land, mean, sea = physical
        terms = (precip * 100 // Q, humidity * 100 // Q, wind * 100 // Q,
                 land * 7 // Q, land * 4 // Q, mean * 65 // Q, sea * 10 // Q)
        key = weather.seed, front, cells, terms
        values = cache.get(key)
        if values is None:
            rows = [v for f, cell in zip(fronts, cells) for v in _token(weather.seed, f, cell)]
            params = 3, *physical, (front // 2) % 120, front % 2, int(front > 0)
            values = native.run("weather", params, rows, 72)
            if values is None:
                return reference(slot, x, y, climate)
            if native.verify:
                actual = [_report(values[i:i+12], dx, dy) for i in range(0, 72, 12)]
                expected = [reference(front * 6 + i, x, y, climate) for i in range(6)]
                native.check("weather", actual, expected)
            cache[key] = values
            if len(cache) > 128:
                cache.popitem(last=False)
        else:
            cache.move_to_end(key)
            if native.verify:
                cached = _report(values[phase*12:phase*12+12], dx, dy)
                if cached != reference(slot, x, y, climate):
                    native.stats["errors"] += 1
                    raise AssertionError("Blood weather cache disagrees with Python")
                return cached
        return _report(values[phase*12:phase*12+12], dx, dy)

    with patch.object(weather, "_v8_report", report):
        yield
