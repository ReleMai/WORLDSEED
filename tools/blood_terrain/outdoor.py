"""Bounded speculative A* for NPC walks. Every entry cost is checked live in order."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
import heapq
from unittest.mock import patch

from worldseed.core.coords import WorldPos
from worldseed.systems import ai, walking


_CENTER = 3280
_SIDE = 81
_CELLS = _SIDE * _SIDE
_ERRORS = (ValueError, OSError, EOFError, RuntimeError)


def _ground(table, state, physical, pos, tags, crossing, wet):
    """Read exactly the same live predicates, including short-circuiting cell_at."""
    key = walking.pos_key(pos.x, pos.y, pos.z)
    fire = getattr(state, "fires", {}).get(key)
    if fire and fire.intensity > 0:
        return table[1]
    fluid = getattr(state, "fluids", {}).get(key)
    if crossing == "bridge":
        return table[2]
    if crossing == "ford":
        return table[4]
    if fluid and fluid.amount >= 220:
        return table[8]
    if "water" in tags or (fluid and fluid.amount >= 120):
        return table[16]
    cell_at = getattr(physical, "cell_at", None)
    if cell_at and not pos.z and getattr(cell_at(pos), "road_ids", ()):
        return table[32]
    flags = 512 if wet else 0
    if "wetland" in tags:
        flags |= 64
    if "rock" in tags or "vegetation" in tags or "farm" in tags:
        flags |= 128
    if "soil" in tags:
        flags |= 256
    return table[flags]


def _target(start, goal, radius):
    # Beyond the square, clipping an axis removes a constant distance from
    # every cell. Subtract it from the waypoint radius too.
    dx, dy = goal.x - start.x, goal.y - start.y
    if max(abs(dx), abs(dy)) > 40:
        dx, dy = max(-40, min(40, dx)), max(-40, min(40, dy))
        radius = abs(dx) + abs(dy) - 24
    return 40 + dx, 40 + dy, radius


def _correct(target, entry, probe):
    """Complete a changed search with compact cell keys and its observed prefix."""
    gx, gy, radius = target
    best = {_CENTER: 0}
    parent = {}
    h = max(0, abs(40 - gx) + abs(40 - gy) - radius) * 8
    queue = [(h, h, 0, 0, _CENTER)]
    serial = nodes = 0
    weight = 1
    while queue and nodes < 1000:
        if nodes == 750 and weight == 1:
            weight = 2
            queue = [(g + 2*h, h, order, g, p) for _, h, order, g, p in queue]
            heapq.heapify(queue)
        _, h, _, distance, cur = heapq.heappop(queue)
        if distance != best[cur]:
            continue
        nodes += 1
        if not h:
            path = [cur]
            while cur != _CENTER:
                cur = parent[cur]
                path.append(cur)
            return path[::-1]
        x = cur % _SIDE
        for nxt in (cur+1 if x < 80 else cur, cur-1 if x else cur, cur+81, cur-81):
            if not 0 <= nxt < _CELLS:
                continue
            previous = best.get(nxt, 1 << 60)
            if distance + 8 >= previous:
                continue
            step = entry[nxt] if nxt in entry else probe(nxt)
            g = distance + step
            if step < 8 or g >= previous:
                continue
            best[nxt] = g
            parent[nxt] = cur
            serial += 1
            h = max(0, abs(nxt % 81 - gx) + abs(nxt // 81 - gy) - radius) * 8
            heapq.heappush(queue, (g + weight*h, h, serial, g, nxt))
    return []


def _decode(values, target):
    if len(values) != 5002 or not 0 <= values[0] <= 4000 or not 0 <= values[1] <= 1000:
        raise ValueError("invalid outdoor record lengths")
    trace = values[2:2 + values[0]]
    path = list(reversed(values[4002:4002 + values[1]]))
    costs = {v % 8192: v // 8192 for v in trace}
    if (len(costs) != len(trace) or _CENTER in costs
            or any(i >= _CELLS or not 0 <= c <= 1024 for i, c in costs.items())):
        raise ValueError("invalid outdoor probes")
    gx, gy, radius = target
    if abs(gx - 40) + abs(gy - 40) <= radius:
        if costs or path != [_CENTER]:
            raise ValueError("invalid stationary route")
    elif [v % 8192 for v in trace[:4]] != [3281, 3279, 3361, 3199]:
        raise ValueError("invalid initial expansion")
    if path:
        if (path[0] != _CENTER or len(set(path)) != len(path)
                or abs(path[-1] % 81 - gx) + abs(path[-1] // 81 - gy) > radius):
            raise ValueError("invalid outdoor endpoints")
        for a, b in zip(path, path[1:]):
            if costs.get(b, 0) < 8 or abs(a % 81 - b % 81) + abs(a // 81 - b // 81) != 1:
                raise ValueError("invalid outdoor step")
    return costs, path


@contextmanager
def outdoor_batches(sim, client, verify=False):
    """One fixed-size rolling estimate, never a cached permission or movement."""
    original = ai.local_path
    plan = sim.npcs._plan_walk
    ground = walking.ground_cost
    stats = dict(batches=0, verified=0, errors=0, fallback=0, corrected=0, dll_ns=0, probes=0,
                 sent=0, baseline=0, changes=0)
    guesses = array("i", [10]) * _CELLS
    changes = {}
    disabled = False
    planning = False
    try:
        table, ns = client.simulation("ws_outdoor_v1", array("i", [8]), array("i", [0]), 1024)
        if len(table) != 1024 or set(table) != {0, 8, 10, 12, 14, 16, 18, 24, 28}:
            raise ValueError("invalid terrain movement costs")
        stats["dll_ns"] += ns
    except _ERRORS:
        if verify:
            raise
        stats["errors"] += 1
        disabled = True

    def movement(state, physical, pos, tags, crossing, wet=False):
        if disabled or state is not sim.state or pos.z or walking.ROAD_COST != 8:
            return ground(state, physical, pos, tags, crossing, wet)
        return _ground(table, state, physical, pos, tags, crossing, wet)

    def search(start, goal, is_passable, max_nodes=1200, *, goal_radius=0, min_cost=1, waypoint=False):
        nonlocal disabled
        options = dict(goal_radius=goal_radius, min_cost=min_cost, waypoint=waypoint)
        if not planning:
            return original(start, goal, is_passable, max_nodes, **options)
        if (disabled or type(start) is not WorldPos or type(goal) is not WorldPos
                or start.z or goal.z or min_cost != 8 or max_nodes != 1000
                or not waypoint or goal_radius not in (0, 1)
                or any(type(a) is not int for a in (start.x, start.y, goal.x, goal.y))):
            stats["fallback"] += 1
            return original(start, goal, is_passable, max_nodes, **options)
        left, top = start.x - 40, start.y - 40
        target = _target(start, goal, goal_radius)
        params = array("i", (left % 81, top % 81, *target))
        try:
            delta = array("i", [-2 if stats["batches"] else -1])
            delta.extend(changes.values())
            values, ns = client.simulation("ws_outdoor_v1", params, delta, 5002)
            costs, path = _decode(values, target)
        except _ERRORS:
            if verify:
                raise
            disabled = True
            stats["errors"] += 1
            stats["fallback"] += 1
            return original(start, goal, is_passable, max_nodes, **options)
        stats["dll_ns"] += ns
        stats["batches"] += 1
        stats["changes"] += len(changes)
        stats["sent"] += 14 + 20 + 8 + 4 * (len(delta) + 2 + len(costs) + len(path))
        stats["baseline"] += 14 + 20 + 8 + 4 * (_CELLS + 5002)
        changes.clear()
        entry = {}

        def point(i):
            return WorldPos(left + i % 81, top + i // 81)

        def probe(i):
            p = point(i)
            step = entry[i] = is_passable(p)
            if type(step) is int and 0 <= step <= 1024:
                slot = p.x % 81 + 81 * (p.y % 81)
                if guesses[slot] != step:
                    guesses[slot] = step
                    changes[slot] = step * 8192 + slot
            return step

        # The next live read is justified only while the full prefix matches.
        # Neither stale occupancy nor wrapping the estimate can affect a move.
        for i, predicted in costs.items():
            if probe(i) != predicted:
                stats["corrected"] += 1
                path = _correct(target, entry, probe)
                break
        stats["probes"] += len(entry)
        result = [start, *(point(i) for i in path[1:])] if path else []
        if verify:
            order = []

            def replay(p):
                i = p.x - left + (p.y - top) * 81
                order.append(i)
                return entry[i]

            expected = original(start, goal, replay, max_nodes, **options)
            if result != expected or order != list(entry):
                raise AssertionError(f"outdoor path or probe mismatch from {start} to {goal}")
            stats["verified"] += 1
        return result

    def walk(*args, **kwargs):
        nonlocal planning
        previous = planning
        planning = True
        try:
            return plan(*args, **kwargs)
        finally:
            planning = previous

    with (patch.object(sim.npcs, "_plan_walk", walk), patch.object(ai, "local_path", search),
          patch.object(walking, "ground_cost", movement)):
        yield stats
