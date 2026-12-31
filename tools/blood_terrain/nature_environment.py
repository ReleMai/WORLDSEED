"""Local environment adapters. Read a bounded snapshot, check, then commit once."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from copy import copy
from functools import partial
from unittest.mock import patch

from worldseed.systems.weather_exposure import fire_spread_chance

from .nature_weather import weather_batches


def _burn(native, reference, hours, inputs):
    fires = list(inputs)
    if not fires:
        return
    rows = [v for f, rain in fires for v in (f.fuel, f.intensity, rain)]
    if (not 1 <= hours <= 1_000_000 or min(rows) < 0 or max(rows[2::3]) > 1000
            or len({id(f) for f, _ in fires}) != len(fires)):
        native.fallback()
        return reference(hours, fires)
    values = native.run("fire", (8, hours), rows, 2 * len(fires))
    if values is None:
        return reference(hours, fires)
    if native.verify:
        shadow = [(copy(f), rain) for f, rain in fires]
        reference(hours, shadow)
        native.check("fire decay", list(values), [v for f, _ in shadow for v in (f.fuel, f.intensity)])
    for i, (f, _) in enumerate(fires):
        f.fuel, f.intensity = values[2*i], values[2*i+1]


def _targets(native, environment, fire, minute):
    probes = list(environment._fire_probes(fire, minute))

    def reference():
        return [(dx, dy) for dx, dy, w, roll in probes
                if roll < fire_spread_chance(fire.intensity, w, dx, dy)]

    rows = []
    for dx, dy, w, roll in probes:
        rain, wetness, wind = w.get("rain", 0), w.get("wetness", 0), w.get("wind_speed", 0)
        if min(rain, wetness, wind) < 0 or max(rain, wetness, wind) > 100:
            native.fallback()
            return reference()
        normal = dx * w.get("wind_dx", 0) + dy * w.get("wind_dy", 0)
        rows.extend((rain, wetness, normal, wind, roll))
    values = native.run("fire", (5, fire.intensity), rows, 4)
    if values is None:
        return reference()
    targets = [(dx, dy) for (dx, dy, _, _), ignite in zip(probes, values) if ignite]
    if native.verify:
        native.check("fire spread", targets, reference())
    return targets


def _balance(native, reference, rows):
    if not rows:
        return []
    data = [v for row in rows for v in row]
    values = native.run("fluids", (17,), data, len(rows))
    if values is None:
        return reference(rows)
    if native.verify:
        native.check("water volume", list(values), reference(rows))
    return values


def _drainage(native, reference, rows):
    if not rows:
        return []
    data = [v for row in rows for v in row]
    values = native.run("drainage", (20,), data, 4 * len(rows))
    if values is None:
        return reference(rows)
    result = [tuple(values[i:i+4]) for i in range(0, len(values), 4)]
    if native.verify:
        native.check("powered drainage", result, reference(rows))
    return result


def _assays(native, reference, rows):
    if not rows:
        return []
    data = [v for row in rows for v in row]
    if (min(data) < 0 or max(data) > 1_000_000 or
            any(r[1] > 100 or r[4] > 100 or r[7] > 255 or r[10] > 1 for r in rows)):
        native.fallback()
        return reference(rows)
    values = native.run("mining", (18,), data, 4 * len(rows))
    if values is None:
        return reference(rows)
    results = [tuple(values[i:i+4]) for i in range(0, len(values), 4)]
    if native.verify:
        native.check("face assays", results, reference(rows))
    return results


def _survey(native, reference, cells, width):
    size = len(cells)
    values = native.run("survey", (19, width), cells, 3 * size)
    if values is None:
        return reference(cells, width)
    result = list(values[:size]), list(values[size:2*size])
    if native.verify:
        native.check("cave distances and exits", result, reference(cells, width))
    return result


@contextmanager
def mining_batches(native, mining):
    with ExitStack() as stack:
        for name, fn in (("_assays", _assays), ("_survey", _survey)):
            if hasattr(mining, name):
                stack.enter_context(patch.object(mining, name, partial(fn, native, getattr(mining, name))))
        yield


@contextmanager
def environment_batches(native, environment):
    with ExitStack() as stack:
        if hasattr(environment, "_pump_lifts"):
            stack.enter_context(patch.object(environment, "_pump_lifts",
                                             partial(_drainage, native, environment._pump_lifts)))
        if hasattr(environment.weather, "_v8_report"):
            stack.enter_context(weather_batches(native, environment.weather))
        for method, fn, args in (
            ("_coarse_burn", _burn, (environment._coarse_burn,)),
            ("_fire_targets", _targets, (environment,)),
            ("_fluid_balance", _balance, (environment._fluid_balance,)),
        ):
            stack.enter_context(patch.object(environment, method, partial(fn, native, *args)))
        yield
