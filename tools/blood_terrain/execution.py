"""Batch settled routes. Only the existing tick may commit a move, in actor order."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from copy import copy
from math import isqrt
from time import perf_counter_ns
from unittest.mock import patch

from tools.blood_terrain.interior_paths import _pack
from worldseed.systems import interiors
from worldseed.systems.interior_state import ACTOR_RADIUS, UNIT, InteriorActor, InteriorPlan


def _geometry(plan):
    if (type(plan) is not InteriorPlan or plan.layout_id == "core:modular_home"
            or len(plan.walls) + len(plan.furniture) > 256 or len(plan.rooms) > 256):
        return None
    return (plan.width, plan.height, plan.version, plan.layout_id,
            tuple((w.x, w.y, w.w, w.h) for w in plan.walls),
            tuple((f.x, f.y, f.w, f.h) for f in plan.furniture if f.solid),
            tuple((r.x, r.y, r.w, r.h) for r in interiors.floor_voids(plan)))


def _route(actor):
    return actor.x, actor.y, tuple(tuple(point) for point in actor.waypoints[:4])


def _check_sweep(plan, geometry, x, y, dx, dy, u, v, move_actor):
    # An unobstructed endpoint alone cannot rule out a jump through a thin
    # wall. Most steps have no obstacle anywhere in their swept rectangle.
    left, top = min(x, x+dx) - ACTOR_RADIUS, min(y, y+dy) - ACTOR_RADIUS
    right, bottom = max(x, x+dx) + ACTOR_RADIUS, max(y, y+dy) + ACTOR_RADIUS
    clear = left >= 0 and top >= 0 and right <= plan.width and bottom <= plan.height
    if clear:
        for obstacles in geometry[4:]:
            if any(left < a+w and right > a and top < b+h and bottom > b for a,b,w,h in obstacles):
                clear = False
                break
    if clear:
        if (u, v) != (x+dx, y+dy):
            raise ValueError("incomplete clear step")
    else:
        probe = InteriorActor(plan.uid, x, y)
        move_actor(plan, probe, dx, dy)
        if (u, v) != (probe.x, probe.y):
            raise ValueError("invalid obstacle slide")


def _decode(values, plan, route, geometry, guard):
    x, y, points = route
    count, clear = values[:2]
    if not 1 <= count <= len(points) or clear not in (0, 1):
        raise ValueError("invalid number of corners")
    moves = []
    consumed = 0
    budget = UNIT
    for i in range(count):
        tx, ty = points[i]
        u, v = values[2+i*2:4+i*2]
        dx, dy = tx - x, ty - y
        distance = isqrt(dx*dx + dy*dy)
        if distance > budget:
            dx, dy = dx*budget//distance, dy*budget//distance
        if (budget <= 0 or not min(0, dx) <= u-x <= max(0, dx)
                or not min(0, dy) <= v-y <= max(0, dy)):
            raise ValueError("movement past a corner or beyond tick budget")
        if distance and guard is not None:
            _check_sweep(plan, geometry, x, y, dx, dy, u, v, guard)
        if (x, y) != (u, v):
            moves.append((u, v))
        blocked = (x, y) == (u, v) != (tx, ty)
        if blocked != bool(clear and i == count-1):
            raise ValueError("invalid blockage")
        if (u, v) == (tx, ty):
            consumed += 1
            budget -= distance
            if i == count-1 and count < len(points) and budget > 0:
                raise ValueError("incomplete movement")
        elif i != count-1:
            raise ValueError("skipped a corner")
        x, y = u, v
    return moves, len(points) if clear else consumed, bool(clear)


def _reference(system, move_actor, plan, actor):
    """Run the game's own walker on a detached actor without alignment or NPC writes."""
    probe = copy(actor)
    probe.waypoints = actor.waypoints.copy()
    isolated = copy(system)
    moves = []

    def step(npc, floor, subject, dx, dy):
        if move_actor(floor, subject, dx, dy):
            moves.append((subject.x, subject.y))
            return True
        return False

    isolated._move_npc = step
    interiors.InteriorSystem._walk_inside(isolated, None, plan, probe)
    return moves, probe.waypoints


@contextmanager
def execution_batches(sim, client, verify=False):
    system = sim.interiors
    original_tick, original_walk = system.tick_update, system._walk_inside
    move_actor = interiors.move_actor  # captured before the individual movement adapter
    stats = dict(batches=0, verified=0, fallback=0, errors=0, batch_ns=0, dll_ns=0,
                 planned=0, applied=0, moved=0, uploads=0, reused=0, stale=0, individual=0)
    floors = {}
    pending = {}
    disabled = False

    def prepare(minute):
        then = perf_counter_ns()
        updates, rows = array("i"), array("i")
        active = {}
        requests = []
        dirty = 0
        for uid, actor in sim.state.interior_actors.items():
            if (uid == "player" or type(actor) is not InteriorActor or actor.last_tick == minute
                    or not actor.waypoints or uid not in sim.state.npcs):
                continue
            key = actor.space_id
            plan = sim.state.interiors.get(key)
            if key not in active:
                geometry = _geometry(plan)
                if geometry is None:
                    continue
                cached = floors.get(key)
                if cached is None or cached[1] != geometry:
                    packed = _pack(plan, (0, 0), (0, 0))
                    if packed is None:
                        continue
                    params, rects = packed
                    if cached is not None:
                        slot = cached[0]
                    elif len(floors) < 128:
                        slot = len(floors)
                    else:
                        # Never evict a slot already referenced by this request.
                        victim = next((k for k in floors if k not in active), None)
                        if victim is None:
                            continue
                        slot = floors.pop(victim)[0]
                    floors[key] = slot, geometry
                    updates.extend((slot, plan.width, plan.height, params[7], len(rects)//4))
                    updates.extend(rects)
                    dirty += 1
                active[key] = floors[key]
            slot, geometry = active[key]
            route = _route(actor)
            x, y, points = route
            if any(len(p) != 2 for p in points):
                continue
            coords = (x, y, *(v for point in points for v in point))
            if any(type(v) is not int or abs(v) > 1_000_000 for v in coords):
                continue
            rows.extend((slot, x, y, len(points), *coords[2:], *([0] * (8-2*len(points)))))
            requests.append((actor, plan, geometry, route))
            if len(requests) == 512:
                break
        if not requests:
            if dirty:
                floors.clear()
            return
        header = array("i", (dirty, len(requests), UNIT, ACTOR_RADIUS))
        values, ns = client.simulation("ws_execution_v1", header, updates + rows, 10 * len(requests))
        if len(values) != len(requests)*10:
            raise ValueError("incomplete movement group")
        for i, (actor, plan, geometry, route) in enumerate(requests):
            result = _decode(values[i*10:i*10+10], plan, route, geometry, None if verify else move_actor)
            if verify:
                moves, consumed, clear = result
                if _reference(system, move_actor, plan, actor) != (moves, [] if clear else actor.waypoints[consumed:]):
                    raise AssertionError(f"Blood route mismatch in {plan.uid} at {route}")
            pending[id(actor)] = plan, geometry, route, result
        stats["planned"] += len(requests)
        stats["uploads"] += dirty
        stats["reused"] += len(active) - dirty
        stats["batch_ns"] += perf_counter_ns() - then
        stats["dll_ns"] += ns
        stats["batches"] += 1
        stats["verified"] += int(verify)

    def tick(minute):
        nonlocal disabled
        if not disabled:
            try:
                prepare(minute)
            except (OSError, ValueError, TypeError, RuntimeError, EOFError, OverflowError):
                if verify:
                    raise
                pending.clear()
                disabled = True
                stats["errors"] += 1
        try:
            return original_tick(minute)
        finally:
            pending.clear()

    def walk(npc, plan, actor):
        saved = pending.pop(id(actor), None)
        if saved is not None:
            floor, geometry, route, result = saved
            if plan is floor and route == _route(actor) and geometry == _geometry(plan):
                moves, consumed, clear = result
                for x, y in moves:
                    old_x, old_y = actor.x, actor.y
                    actor.x, actor.y = x, y
                    system._align_npc(npc, plan, actor, old_x, old_y)
                if clear:
                    actor.waypoints.clear()
                else:
                    del actor.waypoints[:consumed]
                stats["applied"] += 1
                stats["moved"] += len(moves)
                return
            stats["stale"] += 1
        # A new portal, cleared task or changed obstacle needs the live mover.
        stats["individual" if not disabled else "fallback"] += bool(actor.waypoints)
        return original_walk(npc, plan, actor)

    with patch.object(system, "tick_update", tick), patch.object(system, "_walk_inside", walk):
        yield stats
