"""Bounded indoor routes and sliding movement on the current floor geometry."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from copy import copy
from time import perf_counter_ns
from unittest.mock import patch

from worldseed.systems import interiors
from worldseed.systems.interior_state import ACTOR_RADIUS, InteriorActor, InteriorPlan


def _pack(plan, start, target):
    if (plan.layout_id == "core:modular_home" or plan.version not in (1, 2, 3, 4, 5)
            or type(start) is not tuple or type(target) is not tuple or len(start) != 2 or len(target) != 2
            or (plan.version == 5 and len(plan.rooms) > 256)
            or len(plan.walls) + len(plan.furniture) > 256):
        return None
    solids = plan.walls + [f.rect for f in plan.furniture if f.solid]
    if not solids:
        return None
    params = (plan.width, plan.height, ACTOR_RADIUS, *start, *target, len(solids))
    if (any(type(v) is not int or abs(v) > 1_000_000 for v in params)
            or min(params[:2]) < 1 or not 1 <= ACTOR_RADIUS <= 4096):
        return None
    voids = interiors.floor_voids(plan) if plan.version == 5 else ()
    if len(solids) + len(voids) > 256:
        return None
    rects = array("i")
    for rect in (*solids, *voids):
        row = rect.x, rect.y, rect.w, rect.h
        if any(type(v) is not int or abs(v) > 1_000_000 for v in row) or min(rect.w, rect.h) < 1:
            return None
        rects.extend(row)
    return array("i", params), rects


def _decode(values, plan, start, target, *, walking=False):
    if len(values) != 361 or not -1 <= values[0] <= 179:
        raise ValueError("invalid interior reply size")
    count = values[0]
    cutouts = interiors._expanded_obstacles(interiors.floor_voids(plan), ACTOR_RADIUS) if walking else ()
    if count == -1:
        if interiors.segment_clear(plan, start, target) and interiors._visible(start, target, cutouts):
            raise ValueError("worker rejected a clear interior segment")
        return None
    points = [(values[1 + 2 * i], values[2 + 2 * i]) for i in range(count)]
    if (points[-1] if points else start) != target or len({start, *points}) != count + 1:
        raise ValueError("invalid interior path endpoints")
    # Recheck only the chosen segments against the game collision API. The
    # expensive part is evaluating all candidate corners and rejected edges.
    previous = start
    for point in points or [target]:
        if (not interiors.segment_clear(plan, previous, point)
                or not interiors._visible(previous, point, cutouts)):
            raise ValueError("obstructed interior path")
        previous = point
    return points


@contextmanager
def interior_batches(sim, client, verify=False, *, drafts=None):
    """Accept this simulation’s registered floors and explicitly staged geometry only."""
    original = interiors.interior_path
    stats = dict(batches=0, verified=0, fallback=0, errors=0, batch_ns=0, dll_ns=0, points=0)
    disabled = False

    routes = {}
    stats.update(staged=0, reused=0, approaches=0)

    def route(plan, start, target, *, walking=False):
        nonlocal disabled
        staging = bool(drafts) and drafts.get(getattr(plan, "uid", "")) is plan
        if not isinstance(plan, InteriorPlan) or (not staging and sim.state.interiors.get(plan.uid) is not plan):
            return original(plan, start, target, walking=walking)
        then = perf_counter_ns()
        request = None if disabled else _pack(plan, start, target)
        if request is None:
            stats["fallback"] += 1
            return original(plan, start, target, walking=walking)
        if walking:
            # The same packed tail now contributes actual collision corners.
            request[0][7] = len(request[1]) // 4
        if staging and len(routes) >= 192:
            return original(plan, start, target, walking=walking)
        if not staging and routes:
            # Compare dimensions, actor radius, endpoints and every obstacle,
            # including voids. No forecast survives a changed solid.
            cached = routes.pop((plan.uid, start, target), None)
            if cached is not None and cached[0] == request:
                if verify and cached[1] != original(plan, start, target, walking=walking):
                    raise AssertionError(f"Stale interior route for {plan.uid}")
                stats["reused"] += 1
                return cached[1]
        try:
            values, elapsed = client.interior(*request)
            result = _decode(values, plan, start, target, walking=walking)
        except (OSError, ValueError, RuntimeError, EOFError):
            if verify:
                raise
            disabled = True
            stats["errors"] += 1
            return original(plan, start, target, walking=walking)
        stats["batch_ns"] += perf_counter_ns() - then
        stats["dll_ns"] += elapsed
        stats["batches"] += 1
        stats["points"] += len(result or ())
        if verify:
            expected = original(plan, start, target, walking=walking)
            if result != expected:
                raise AssertionError(f"Interior path mismatch in {plan.uid} from {start} to {target}")
            stats["verified"] += 1
        if staging:
            routes[plan.uid, start, target] = request, copy(result)
            stats["staged"] += 1
        return result

    def approach(plan, fixture):
        nonlocal disabled
        if (fixture is None or not isinstance(plan, InteriorPlan)
                or sim.state.interiors.get(plan.uid) is not plan):
            return reference(plan, fixture)
        then = perf_counter_ns()
        exit_point = (plan.entry_x, plan.entry_y)
        request = None if disabled else _pack(plan, exit_point, (fixture.x, fixture.y))
        if request is None or any(type(v) is not int or not 1 <= v <= 1_000_000
                                  for v in (fixture.w, fixture.h)):
            stats["fallback"] += 1
            return reference(plan, fixture)
        params, rects = request
        params.extend((fixture.w, fixture.h))
        faces = system.fixture_faces(fixture)
        try:
            values, elapsed = client.simulation("ws_indoor_move_v1", params, rects, 363)
            if len(values) != 363:
                raise ValueError("incomplete approach")
            location = values[0], values[1]
            if location == (-1, -1) and values[2] == -1:
                location = None
            elif location not in faces or _decode(values[2:], plan, location, exit_point) is None:
                raise ValueError("invalid fixture approach")
        except (OSError, ValueError, TypeError, RuntimeError, EOFError):
            if verify:
                raise
            disabled = True
            stats["errors"] += 1
            return reference(plan, fixture)
        # A rejected target could strand carried goods. Verify negative
        # answers even outside comparison mode before denying the worker.
        if verify or location is None:
            expected = next((p for p in faces if original(plan, p, exit_point) is not None), None)
            if expected != location:
                if verify:
                    raise AssertionError(f"Fixture approach mismatch in {plan.uid} for {fixture.uid}")
                disabled = True
                stats["errors"] += 1
                return expected
            stats["verified"] += int(verify)
        stats["batch_ns"] += perf_counter_ns() - then
        stats["dll_ns"] += elapsed
        stats["approaches"] += 1
        stats["batches"] += 1
        return location

    with ExitStack() as scope:
        scope.enter_context(patch.object(interiors, "interior_path", route))
        system = getattr(sim, "interiors", None)
        if type(system) is interiors.InteriorSystem and "fixture_use_position" not in vars(system):
            reference = system.fixture_use_position
            scope.enter_context(patch.object(system, "fixture_use_position", approach))
        yield stats


@contextmanager
def movement_batches(sim, client, verify=False):
    """Return a checked position before changing the actor or handling a portal."""
    original = interiors.move_actor
    stats = dict(batches=0, verified=0, fallback=0, errors=0, batch_ns=0, dll_ns=0, moved=0)
    disabled = False

    def move(plan, actor, dx, dy):
        nonlocal disabled
        if not isinstance(plan, InteriorPlan) or sim.state.interiors.get(plan.uid) is not plan:
            return original(plan, actor, dx, dy)
        then = perf_counter_ns()
        if disabled or type(actor) is not InteriorActor or type(dx) is not int or type(dy) is not int:
            stats["fallback"] += 1
            return original(plan, actor, dx, dy)
        start = actor.x, actor.y
        step = max(-4000, min(4000, dx)), max(-4000, min(4000, dy))
        request = _pack(plan, start, step)
        if request is None:
            stats["fallback"] += 1
            return original(plan, actor, dx, dy)
        try:
            values, elapsed = client.simulation("ws_indoor_move_v1", *request, 2)
            x, y = values
            if (type(x) is not int or type(y) is not int
                    or not min(0, step[0]) <= x - actor.x <= max(0, step[0])
                    or not min(0, step[1]) <= y - actor.y <= max(0, step[1])):
                raise ValueError("invalid indoor displacement")
            moved = start != (x, y)
            if moved and not interiors.position_clear(plan, x, y):
                raise ValueError("obstructed indoor destination")
        except (OSError, ValueError, TypeError, RuntimeError, EOFError):
            if verify:
                raise
            stats["errors"] += 1
            disabled = True
            return original(plan, actor, dx, dy)
        stats["batch_ns"] += perf_counter_ns() - then
        stats["dll_ns"] += elapsed
        stats["batches"] += 1
        if verify:
            # Only x and y change during collision. The caller still owns
            # waypoint consumption, facing, alignment and door transitions.
            probe = copy(actor)
            expected = original(plan, probe, dx, dy)
            if (x, y, moved) != (probe.x, probe.y, expected):
                raise AssertionError(f"Indoor movement mismatch in {plan.uid} from {start} by {step}")
            stats["verified"] += 1
        if moved:
            actor.x, actor.y = x, y
            stats["moved"] += 1
        return moved

    with patch.object(interiors, "move_actor", move):
        try:
            yield stats
        finally:
            disabled = True
            client = None
