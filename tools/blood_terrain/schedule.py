"""Bounded game-clock and timetable projections for one running simulation."""
from __future__ import annotations

from array import array
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import replace
from functools import lru_cache
from unittest.mock import patch

from worldseed.sim import timing
from worldseed.systems import ai, interiors, npc_schedule

FAILURES = (OSError, RuntimeError, ValueError, EOFError)


@contextmanager
def schedule_batches(sim, client, verify=False):
    stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0,
                 routines=0, boundaries=0, ticks=0, hours=0, templates=0)
    disabled = False
    identities = OrderedDict()

    def request(params, rows, size):
        values, elapsed = client.simulation("ws_schedule_v1", array("i", params), array("i", rows), size)
        stats["batches"] += 1
        stats["dll_ns"] += elapsed
        return values

    @lru_cache(maxsize=128)
    def stream(phase, tick_phase, length, step, limit, coarse):
        # One entry per distinct phase. Large advances jump between hours.
        capacity = length // 60 + 1 + (length // step + 1 if length <= limit and not coarse else 0)
        v = request([0, phase, length, step, tick_phase, limit, int(coarse)], [0], capacity + 2)
        if v[0] not in (0, 1) or not 0 <= v[1] <= capacity:
            raise ValueError("invalid event count")
        replay = bool(v[0])
        events = []
        last_hour, last_tick = -phase, -tick_phase
        for encoded in v[2:2 + v[1]]:
            offset, hourly, fixed = encoded >> 2, bool(encoded & 1), bool(encoded & 2)
            if (not (hourly or fixed) or not 0 < offset <= length or (events and offset <= events[-1][0])
                    or (hourly and offset != last_hour + 60) or (fixed and offset != last_tick + step)):
                raise ValueError("invalid boundary order")
            if hourly:
                last_hour = offset
            if fixed:
                last_tick = offset
            events.append((offset, hourly, fixed))
        if (replay != (not coarse and length <= limit) or last_hour + 60 <= length
                or (replay and last_tick + step <= length) or (not replay and last_tick > 0)):
            raise ValueError("incomplete boundary stream")
        return replay, tuple(events)

    def boundaries(start, end, coarse):
        nonlocal disabled
        step = max(1, int(timing.SIMULATION_TICK_MINUTES))
        limit = int(timing.ACTIVE_TICK_REPLAY_LIMIT_MINUTES)
        if disabled or not (0 < end-start <= 43200 and step <= 1440 and 0 <= limit <= 1440):
            stats["fallback"] += 1
            return timing.time_boundaries(start, end, coarse)
        try:
            replay, offsets = stream(start % 60, start % step, end-start, step, limit, coarse)
        except FAILURES:
            if verify:
                raise
            disabled = True
            stats["errors"] += 1
            return timing.time_boundaries(start, end, coarse)
        events = tuple((start + delta, hour, tick) for delta, hour, tick in offsets)
        if verify:
            expected, reference = timing.time_boundaries(start, end, coarse)
            if replay != expected or events != tuple(reference):
                raise AssertionError(f"event order differs at {start}..{end}")
            stats["verified"] += 1
        stats["ticks"] += sum(e[2] for e in events)
        stats["hours"] += sum(e[1] for e in events)
        stats["boundaries"] += 1
        return replay, events

    @lru_cache(maxsize=64)
    def compile_day(anchor, phases):
        # Label IDs distinguish, for example, breakfast and dinner. Leisure
        # uses a placeholder because its label depends on live hunger and skills.
        labels = tuple(dict.fromkeys((action, label) for _, action, label in phases))
        rows = [v for length, action, label in phases for v in (length, labels.index((action, label)))]
        v = request([1, anchor], rows, 1 + 3 * (len(phases) + 1))
        if not 1 <= v[0] <= len(phases) + 1:
            raise ValueError("invalid routine length")
        slots = []
        for i in range(v[0]):
            start, end, index = v[3*i+1:3*i+4]
            if not (len(slots) == start < end <= 1440 and 0 <= index < len(labels)):
                raise ValueError("invalid routine interval")
            block = npc_schedule.ScheduleBlock(start, end, *labels[index])
            slots.extend([block] * (end-start))
        if len(slots) != 1440:
            raise ValueError("incomplete day")
        stats["templates"] += 1
        return tuple(slots)

    def current(npc, seed, minute):
        nonlocal disabled
        reference = npc_schedule.schedule_at
        if disabled or seed != sim.seed or sim.state.npcs.get(npc.uid) is not npc:
            return reference(npc, seed, minute)
        key = (npc.uid, npc.occupation, npc.age < 16, frozenset(npc.traits), bool(npc.employment))
        table = identities.get(key)
        if table is None:
            anchor, phases = npc_schedule._routine_phases(npc, seed, "")
            try:
                table = compile_day(anchor, tuple(phases))
            except FAILURES:
                if verify:
                    raise
                disabled = True
                stats["errors"] += 1
                return reference(npc, seed, minute)
            identities[key] = table
            if len(identities) > 4096:
                identities.popitem(last=False)
        else:
            identities.move_to_end(key)
        block = table[int(minute) % 1440]
        if block.activity == "leisure":
            block = replace(block, label=npc_schedule._leisure_label(npc, seed))
        stats["routines"] += 1
        if verify:
            if block != reference(npc, seed, minute):
                raise AssertionError(f"routine differs for {npc.uid} at {minute}")
            stats["verified"] += 1
        return block

    with (patch.object(sim, "_time_boundaries", boundaries, create=True),
          patch.object(ai, "schedule_at", current), patch.object(interiors, "schedule_at", current)):
        try:
            yield stats
        finally:
            disabled = True
            identities.clear()
            compile_day.cache_clear()
            stream.cache_clear()
