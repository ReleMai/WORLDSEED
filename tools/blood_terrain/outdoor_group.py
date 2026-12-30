"""One speculative A* packet for already pending outdoor walks in a fixed tick."""
from __future__ import annotations

from array import array
import sys

from worldseed.core.coords import WorldPos


def forecast(actors, sim, minute, estimates, client, stats, target, decode):
    """No live weather, traffic, permissions, cache touches or goal selection."""
    if type(actors) not in (tuple, list) or len(actors) < 2:
        return {}
    candidates = []
    state = sim.state
    if minute is None:
        minute = state.clock_minute
    for npc in actors:
        if not npc.tasks or npc.z or npc.uid in state.interior_actors:
            continue
        task = npc.tasks[0]
        # Meeting points and staged thresholds are normally redirected.
        if (task.get("kind") != "move" or task.get("_local_path") or task.get("z", 0)
                or task.get("meet_uid") or task.get("_stage")
                or task.get("_route_failures")
                or task.get("_yield_until", -1) > minute or task.get("_closed_until", -1) > minute):
            continue
        x, y = task.get("x"), task.get("y")
        if (type(x) is not int or type(y) is not int or type(npc.x) is not int or type(npc.y) is not int
                or abs(npc.x-x) + abs(npc.y-y) <= (0 if task.get("exact") else 1)):
            continue
        # Long searches and queued actors often overflow the small pooled
        # trace. Leave those to the normal full-size live search.
        if abs(npc.x-x) + abs(npc.y-y) > 12:
            continue
        candidates.append((id(npc), WorldPos(npc.x, npc.y), WorldPos(x, y)))
        if len(candidates) == 24:
            break
    count = len(candidates)
    if count < 2:
        return {}

    # Only a guess. Earlier walkers can move, or a task may change before
    # its turn. The normal planner will still check each visited cell.
    occupied = {(npc.x, npc.y) for npc in actors if not npc.z and npc.uid not in state.interior_actors}
    player = getattr(sim, "player_pos", None)
    if type(player) is WorldPos and not player.z:
        occupied.add((player.x, player.y))
    params = array("i", [-8, count])
    rows = array("i")
    requests = []
    for uid, start, goal in candidates:
        dest = target(start, goal, 0)
        data = estimates.window(start.x-40, start.y-40, False, occupied, ())
        params.extend(dest)
        rows.frombytes(data)
        requests.append((uid, start, goal, dest, data))
    if sys.byteorder != "little":
        rows.byteswap()
    words = 258 * count
    reply, ns = client.simulation("ws_outdoor_v1", params, rows, words)
    if len(reply) != words:
        raise ValueError("truncated outdoor group")
    stats["dll_ns"] += ns
    stats["passes"] += 1
    stats["sent"] += 14 + 8 + 4 * (len(rows) + len(params) + words)
    stats["groups"] += 1
    stats["predicted"] += count
    pending = {}
    offset = 2 * count
    for j, (uid, start, goal, dest, data) in enumerate(requests):
        n, m = reply[2*j], reply[2*j+1]
        if (n, m) == (-1, 0):
            stats["oversize"] += 1
            continue
        if not (0 <= n <= 4000 and 0 <= m <= 1000 and offset + n + m <= words):
            raise ValueError("invalid grouped outdoor record lengths")
        trace = reply[offset:offset+n]
        path = reply[offset+n:offset+n+m]
        costs, steps = decode(trace, path, dest, {}, data)
        pending[uid] = start, goal, dest, data, trace, costs, steps
        offset += n + m
    return pending
