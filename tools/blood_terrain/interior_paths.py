"""One bounded visibility graph from the current floor's actual geometry."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from time import perf_counter_ns
from unittest.mock import patch

from worldseed.systems import interiors
from worldseed.systems.interior_state import ACTOR_RADIUS, InteriorPlan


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


def _decode(values, plan, start, target):
    if len(values) != 361 or not -1 <= values[0] <= 179:
        raise ValueError("invalid interior reply size")
    count = values[0]
    if count == -1:
        if interiors.segment_clear(plan, start, target):
            raise ValueError("worker rejected a clear interior segment")
        return None
    points = [(values[1 + 2 * i], values[2 + 2 * i]) for i in range(count)]
    if (points[-1] if points else start) != target or len({start, *points}) != count + 1:
        raise ValueError("invalid interior path endpoints")
    # Recheck only the chosen segments against the game collision API. The
    # expensive part is evaluating all candidate corners and rejected edges.
    previous = start
    for point in points or [target]:
        if not interiors.segment_clear(plan, previous, point):
            raise ValueError("obstructed interior path")
        previous = point
    return points


@contextmanager
def interior_batches(sim, client, verify=False):
    """Accelerate only this simulation's registered floors, including changes to furniture."""
    original = interiors.interior_path
    stats = dict(batches=0, verified=0, fallback=0, errors=0, batch_ns=0, dll_ns=0, points=0)
    disabled = False

    def route(plan, start, target):
        nonlocal disabled
        if not isinstance(plan, InteriorPlan) or sim.state.interiors.get(plan.uid) is not plan:
            return original(plan, start, target)
        then = perf_counter_ns()
        request = None if disabled else _pack(plan, start, target)
        if request is None:
            stats["fallback"] += 1
            return original(plan, start, target)
        try:
            values, elapsed = client.interior(*request)
            result = _decode(values, plan, start, target)
        except (OSError, ValueError, RuntimeError, EOFError):
            if verify:
                raise
            disabled = True
            stats["errors"] += 1
            return original(plan, start, target)
        stats["batch_ns"] += perf_counter_ns() - then
        stats["dll_ns"] += elapsed
        stats["batches"] += 1
        stats["points"] += len(result or ())
        if verify:
            expected = original(plan, start, target)
            if result != expected:
                raise AssertionError(f"Interior path mismatch in {plan.uid} from {start} to {target}")
            stats["verified"] += 1
        return result

    with patch.object(interiors, "interior_path", route):
        yield stats
