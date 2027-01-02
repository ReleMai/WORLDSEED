"""Scoped preview of individual goal scoring and named workers' job ranking."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from copy import copy
from itertools import chain, islice
from unittest.mock import patch

from tools.blood_terrain.routines import TickDecisions
from worldseed.systems import ai, moodlets


# Lexical order is the last tie-breaker in NPCSystem.select_utility_goal.
GOALS = ("drink", "eat", "guard", "heal", "learn", "rest", "socialize", "steal", "work", "worship")
_INDEX = {key: i for i, key in enumerate(GOALS)}
_BITS = {key: 1 << i for key, i in _INDEX.items()}
_MAX_OFFERS = 4096


def _utility_row(system, npc, town, minute):
    needs = npc.needs
    values = (npc.hunger, npc.thirst, npc.rest, npc.hp, needs.get("social", 0),
              needs.get("health", 0), needs.get("faith", 0), needs.get("learning", 0))
    if any(type(v) is not int or not 0 <= v <= 10000 for v in values):
        return None
    # Use the live schedule provider, including the optional schedule adapter.
    block = ai.schedule_at(npc, system.seed, minute)
    planned = ai.preferred_goal(npc, system.seed, minute, block)
    bias = system._routine_bias(npc, minute, block, planned)[planned]
    faction = system.state.factions.get(npc.faction_id)
    flags = (int(bool(npc.workplace_id or npc.employment))
             | (2 if npc.occupation == "guard" else 0)
             | (4 if faction and faction.at_war else 0)
             | (8 if "ambitious" in npc.traits else 0)
             | (16 if "kind" in npc.traits else 0)
             | (32 if npc.occupation == "scholar" or "curious" in npc.traits
                or npc.age < 16 or planned == "learn" else 0)
             | (64 if npc.occupation == "priest" or values[6] > 55 or planned == "worship" else 0)
             | (128 if ai.npc_water.retry_later(npc, town, minute) else 0))
    urgent = sum(_BITS[key] for key in system._urgent_goals(npc, town, minute))
    blocked = 0
    for m in npc.memories:
        if m.get("type") == "route_blocked" and 0 <= minute - m["minute"] < 45:
            blocked |= _BITS.get(m.get("subject"), 0)
    company = tuple(moodlets.company(npc, minute))
    return array("i", (*values, _INDEX[planned], bias, _INDEX.get(npc.goal, -1), blocked, flags, urgent,
                       moodlets.bonus(company, "charm"), moodlets.bonus(company, "vigor")))


def _offer_rows(offers):
    # Keep Python string ordering, including modded IDs, without hashing.
    processes = {v: i for i, v in enumerate(sorted({offer[2] for offer in offers}))}
    workers = {v: i for i, v in enumerate(sorted({offer[3] for offer in offers}))}
    rows = array("i")
    for priority, demand, process, worker in offers:
        if (not isinstance(priority, int) or not isinstance(demand, int)
                or not -2**31 <= priority < 2**31 or not -2**31 <= demand < 2**31):
            return None
        rows.extend((priority, demand, processes[process], workers[worker]))
    return rows


def _validate_goal(rows, index, value):
    blocked, urgent = rows[11], rows[13]
    eligible = urgent & ~blocked or (1023 if urgent & _BITS["steal"] else 895) & ~blocked
    if not (0 <= index < len(GOALS) and eligible & (1 << index) and -10000 <= value <= 50100):
        raise ValueError("invalid utility reply")


@contextmanager
def decision_batches(sim, client, verify=False):
    system, economy = sim.npcs, sim.economy
    original = system.select_utility_goal
    work = economy._best_work_offer
    stats = dict(batches=0, goals=0, occupations=0, offers=0, verified=0, errors=0, fallback=0, dll_ns=0)
    disabled = False

    group = TickDecisions(system, client, stats, verify)

    def indexed(actors, minute=None):
        nonlocal disabled
        if not disabled:
            try:
                group.prepare(actors, minute, _utility_row, GOALS, _validate_goal)
            except (OSError, ValueError, RuntimeError, EOFError):
                group.clear()
                if verify:
                    raise
                stats["errors"] += 1
                disabled = True
        try:
            yield from group.indexed(actors, minute)
        finally:
            group.clear()

    def choose(mode, rows, offers=None):
        nonlocal disabled
        try:
            output, ns = client.simulation("ws_decisions_v1", array("i", [mode]), rows, 2)
            index, value = output
            if mode == 0:
                _validate_goal(rows, index, value)
            elif not ((index == -1 and value == 0) or
                      (0 <= index < len(offers) and value == offers[index][0] and value != 0
                       and (offers[index][1] > 0 or value > 1))):
                raise ValueError("invalid job reply")
        except (OSError, ValueError, RuntimeError, EOFError):
            stats["errors"] += 1
            disabled = True
            if verify:
                raise
            return None
        stats["batches"] += 1
        stats["dll_ns"] += ns
        return index, value

    def goal(npc, town, minute):
        rows = None if disabled else _utility_row(system, npc, town, minute)
        cached = group.goals.pop(id(npc), None)
        grouped = cached is not None and cached[0] == rows
        if grouped:
            reply = cached[1]
            stats["grouped_goals"] += 1
        else:
            stats["invalidated"] += int(cached is not None)
            reply = choose(0, rows) if rows is not None else None
        if reply is None:
            stats["fallback"] += 1
            return original(npc, town, minute)
        result = GOALS[reply[0]], reply[1]
        if verify and not grouped:
            # The reference writes only these two scalar fields. Check a copy
            # before committing either to the live actor.
            expected = original(copy(npc), town, minute)
            if result != expected:
                raise AssertionError(f"utility mismatch for {npc.uid}: {result} != {expected}")
            stats["verified"] += 1
        stats["goals"] += 1
        npc.goal, npc.goal_score = result
        return result

    def rank(offers):
        if disabled:
            stats["fallback"] += 1
            return work(offers)
        # Single-pass physical checks, even when the worker fails mid-call.
        stream = iter(offers)
        group = list(islice(stream, _MAX_OFFERS + 1))
        if not group:
            return None
        rows = _offer_rows(group) if len(group) <= _MAX_OFFERS else None
        reply = choose(1, rows, group) if rows is not None else None
        if reply is None:
            stats["fallback"] += 1
            return work(chain(group, stream))
        result = None if reply[0] == -1 else group[reply[0]][2:]
        if verify:
            expected = work(group)
            if result != expected:
                raise AssertionError(f"work offer mismatch: {result} != {expected}")
            stats["verified"] += 1
        stats["occupations"] += 1
        stats["offers"] += len(group)
        return result

    with (patch.object(system, "select_utility_goal", goal),
          patch.object(system, "_indexed_tick_npcs", indexed),
          patch.object(system, "_routine_clock", group.deadline),
          patch.object(economy, "_best_work_offer", rank)):
        try:
            yield stats
        finally:
            disabled = True
            client = None
