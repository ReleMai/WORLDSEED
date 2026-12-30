"""Local environment adapters. Read a bounded snapshot, check, then commit once."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from copy import copy
from functools import partial
from unittest.mock import patch

from worldseed.systems.state import FluidCell, pos_key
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


def _flow(native, environment, reference):
    fluids = environment.state.fluids
    n = len(fluids)
    if not n:
        return
    if n > 240000 // 3:
        native.fallback()
        return reference()
    indices = {key: i for i, key in enumerate(fluids)}
    rows, destinations = [], []
    for i, (source, f) in enumerate(fluids.items()):
        if not 0 <= f.amount <= 255 or source != pos_key(f.x, f.y, f.z):
            native.fallback()
            return reference()
        below = indices.get(pos_key(f.x, f.y, f.z - 1), -1)
        x = f.x + (1 if (f.x + f.y) % 2 == 0 else -1)
        key = pos_key(x, f.y, f.z)
        # The parity rule pairs neighbors bijectively. A missing destination
        # is unique to this source and cannot itself act until the next step.
        rows.extend((f.amount, below, indices.get(key, n+i)))
        destinations.append((key, x))
    values = native.run("fluids", (6,), rows, 3 * n)
    if values is None:
        return reference()
    additions, removed = {}, []
    for i, (key, f) in enumerate(fluids.items()):
        if values[i] == 0:
            removed.append(key)
        if values[n+i]:
            dst, x = destinations[i]
            additions[dst] = FluidCell(x, f.y, f.z, f.fluid, values[n+i], f.contamination)
    if native.verify:
        shadow = copy(environment)
        shadow.state = copy(environment.state)
        shadow.state.fluids = {k: copy(f) for k, f in fluids.items()}
        reference.__func__(shadow)
        result = {}
        for i, (key, f) in enumerate(fluids.items()):
            if values[i]:
                result[key] = copy(f)
                result[key].amount = values[i]
        result.update(additions)
        native.check("fluid flow", list(result.items()), list(shadow.state.fluids.items()))
    for i, f in enumerate(fluids.values()):
        f.amount = values[i]
    fluids.update(additions)
    for key in removed:
        del fluids[key]


@contextmanager
def environment_batches(native, environment):
    with ExitStack() as stack:
        if hasattr(environment.weather, "_v8_report"):
            stack.enter_context(weather_batches(native, environment.weather))
        for method, fn, args in (
            ("_coarse_burn", _burn, (environment._coarse_burn,)),
            ("_fire_targets", _targets, (environment,)),
            ("_flow_fluids", _flow, (environment, environment._flow_fluids)),
        ):
            stack.enter_context(patch.object(environment, method, partial(fn, native, *args)))
        yield
