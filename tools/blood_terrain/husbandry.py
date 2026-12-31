"""Detached field and wildlife batches. Validate the entire reply before applying it."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from copy import copy
from unittest.mock import patch

from worldseed.systems import draft_teams, field_cycle, population_cycle
from .nature import _Kernels
from .worker import MAX_SIM_WORDS


_SYMBOL = "ws_husbandry_v1"


def _soil(soil):
    if soil is None:
        return (0,) * 6
    return (soil.nitrogen, soil.phosphorus, soil.potassium, soil.disease_pressure, soil.organic, soil.root_water)


def _write_soil(soil, row):
    (soil.nitrogen, soil.phosphorus, soil.potassium, soil.disease_pressure, soil.organic, soil.root_water) = row


def _state(plot, soil):
    return (plot.moisture, plot.health, plot.disease, plot.growth, int(plot.mature), *_soil(soil))


def _invalid_result(native, values, limits):
    # Verification compares every word with Python. During normal play reject
    # an out-of-range packet in full before writing its first row.
    if native.verify:
        return False
    for i, value in enumerate(values):
        if type(value) is not int or not 0 <= value <= limits[i % len(limits)]:
            native.client = None
            native.stats["errors"] += 1
            native.fallback()
            return True
    return False


_SOIL_LIMITS = (100, 100, 100, 100, 100, 60)
_PLOT_LIMITS = (100, 100, 100, 2_000_000_000, 1, *_SOIL_LIMITS, 100, 20)
_COHORT_LIMITS = (2_000_000, 100, 100, 100, 999, 999)


@contextmanager
def _fields(env, native):
    grow, daily = env._grow_plots, env.daily_update

    def advance(minute, hours, inputs):
        plots = list(inputs)
        if not plots:
            return
        deep = any(plot[2] and plot[2].subsoil_capacity for plot in plots)
        stride = 15 if deep else 13
        if not 1 <= hours <= 1_000_000:
            native.fallback()
            return grow(minute, hours, plots)
        rows, seen = [], set()
        # Beds with identical state, crop requirements and weather advance
        # identically. Send each distinct row once while retaining every owner.
        groups, offsets = {}, []
        for plot, crop, soil, rain, good, season in plots:
            # Mods can alias beds. Preserve sequential writes in that case.
            if id(plot) in seen or (soil and id(soil) in seen):
                native.fallback()
                return grow(minute, hours, plots)
            seen.update((id(plot), id(soil)))
            bank = ((soil.subsoil_water, soil.subsoil_capacity) if soil else (0, 0)) if deep else ()
            row = (*_state(plot, soil), int(soil is not None), crop.nitrogen, crop.phosphorus,
                   crop.potassium, crop.water_use, crop.growth_hours, int(crop.disease_family == "legume"),
                   int(good), int(season), plot.weeds, plot.vermin, *bank, *rain)
            offset = groups.get(row)
            if offset is not None:
                offsets.append(offset)
                continue
            if (min(row) < 0 or row[3] > 2_000_000_000 or row[16] > 1_000_000
                    or len(rain) != min(hours, 24)
                    or max(*row[:3], *row[4:16], *row[17:]) > 1000):
                native.fallback()
                return grow(minute, hours, plots)
            groups[row] = stride * len(groups)
            offsets.append(groups[row])
            rows.extend(row)
        params = (6 if deep else 5, hours, (minute // 60) % 6)
        values = native.run("crops", params, rows, stride * len(groups), symbol=_SYMBOL)
        limits = (*_PLOT_LIMITS, 240, 240) if deep else _PLOT_LIMITS
        if values is None or _invalid_result(native, values, limits):
            return grow(minute, hours, plots)
        if deep and any(values[i+13] > values[i+14] or values[i+14] != rows[j+23]
                        for i,j in zip(range(0,len(values),stride),range(0,len(rows),24+min(hours,24)))):
            native.stats["errors"] += 1
            if native.verify:
                raise AssertionError("Blood subsoil water escaped its surveyed capacity")
            native.client = None
            native.fallback()
            return grow(minute, hours, plots)
        if native.verify:
            shadow = [(copy(c), crop, copy(soil), *rest) for c, crop, soil, *rest in plots]
            grow(minute, hours, shadow)
            expected = []
            for c, _, soil, *_ in shadow:
                expected.extend((*_state(c, soil), c.weeds, c.vermin))
                if deep:
                    expected.extend((soil.subsoil_water, soil.subsoil_capacity) if soil else (0, 0))
            actual = [v for a in offsets for v in values[a:a+stride]]
            native.check("crops", actual, expected)
        for a, (plot, _, soil, *_) in zip(offsets, plots):
            plot.moisture, plot.health, plot.disease, plot.growth = values[a:a+4]
            plot.mature = bool(values[a+4])
            plot.weeds, plot.vermin = values[a+11:a+13]
            if soil:
                _write_soil(soil, values[a+5:a+11])
                if deep:
                    soil.subsoil_water = values[a+13]

    def fallow(minute):
        beds = [s for key, s in env.state.soils.items() if key not in env.state.crops]
        if not beds:
            return
        if len(beds) * 6 > MAX_SIM_WORDS:
            native.fallback()
            return daily(minute)
        rows = [v for soil in beds for v in _soil(soil)]
        if len(set(map(id, beds))) != len(beds) or min(rows) < 0 or max(rows) > 1000:
            native.fallback()
            return daily(minute)
        values = native.run("soils", (2,), rows, len(rows), symbol=_SYMBOL)
        if values is None or _invalid_result(native, values, _SOIL_LIMITS):
            return daily(minute)
        if native.verify:
            expected = []
            for soil in map(copy, beds):
                field_cycle.rest(soil)
                expected.extend(_soil(soil))
            native.check("soils", list(values), expected)
        for i, soil in enumerate(beds):
            _write_soil(soil, values[6*i:6*i+6])

    reference = env._channel_flow

    def channel_flow(rows, count):
        values = native.run("channels", (4, count), [v for row in rows for v in row], len(rows), symbol=_SYMBOL)
        if values is None or _invalid_result(native, values, (100,)):
            return reference(rows, count)
        if native.verify:
            native.check("channels", list(values), reference(rows, count))
        elif sum(values) != sum(row[0] for row in rows):
            native.stats["errors"] += 1
            native.fallback()
            native.client = None
            return reference(rows, count)
        return values

    with patch.object(env, "_grow_plots", advance), patch.object(env, "daily_update", fallow), \
            patch.object(env, "_channel_flow", channel_flow):
        yield


@contextmanager
def _ecology(ecology, native):
    reference = ecology._advance_cohorts

    def advance(minute):
        members, survey = population_cycle.census(ecology.state, ecology.registry)
        if not members:
            return
        season = (minute // 43200) % 4
        if len(survey) * len(survey[0]) > MAX_SIM_WORDS:
            native.fallback()
            return population_cycle.commit(members, population_cycle.simulate(survey, season))
        rows = [v for row in survey for v in row]
        if min(rows) < -1 or max(rows) > 1_000_000 or len(set(map(id, members))) != len(members):
            native.fallback()
            return reference(minute)
        values = native.run("cohorts", (3, season), rows, 6 * len(members), symbol=_SYMBOL)
        if values is None or _invalid_result(native, values, _COHORT_LIMITS):
            return reference(minute)
        if native.verify:
            expected = population_cycle.simulate(survey, season)
            native.check("cohorts", list(values), [v for row in expected for v in row])
        population_cycle.commit(members, (values[i:i+6] for i in range(0, len(values), 6)))

    with patch.object(ecology, "_advance_cohorts", advance):
        yield


def _draft_condition(native, rows):
    # Earlier callers omit the species lane and always mean cattle.
    flat = [v for row in rows for v in (row if len(row) == 9 else (*row, 0))]
    values = native.run("draft", (8,), flat, 5*len(rows), symbol=_SYMBOL)
    if values is None or _invalid_result(native, values, (85, 100, 100, 1000000, 1000000)):
        return draft_teams.condition(rows)
    if native.verify:
        native.check("draft", list(values), draft_teams.condition(rows))
    elif any(values[5*i+3] > row[6] or values[5*i+4] > row[7] for i, row in enumerate(rows)):
        native.stats["errors"] += 1
        native.client = None
        native.fallback()
        return draft_teams.condition(rows)
    return values


@contextmanager
def husbandry_scope(sim, native):
    with ExitStack() as scope:
        native.stats.setdefault("draft", 0)
        scope.enter_context(patch.object(sim, "_draft_condition",
                                        lambda rows: _draft_condition(native, rows), create=True))
        if getattr(sim, "environment", None) is not None:
            scope.enter_context(_fields(sim.environment, native))
        if getattr(sim, "ecology", None) is not None:
            scope.enter_context(_ecology(sim.ecology, native))
        yield native.stats


def husbandry_batches(sim, client, verify=False):
    """Use the same detached snapshots in isolated benchmarks and live gameplay."""
    return husbandry_scope(sim, _Kernels(client, verify))
