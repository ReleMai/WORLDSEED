"""Outdoor search with ordered live probes and bounded native corrections."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from functools import lru_cache
import sys
from unittest.mock import patch

from tools.blood_terrain.outdoor_group import forecast
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.systems import ai, walking
from worldseed.systems.building import BuildingSystem
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem
from worldseed.world.world import World


_CENTER = 3280
_SIDE = 81
_CELLS = _SIDE * _SIDE
_END = 1 << 24
_ERRORS = (ValueError, OSError, EOFError, RuntimeError)
# Check every slot the adapter can read. An incompatible library may return
# the right set of costs but map a blocked cell to a traversable one.
_WALKING_SLOTS = {
    1: 0, 2: 8, 4: 16, 8: 0, 16: 28, 32: 8,
    0: 10, 64: 18, 128: 14, 256: 10,
    512: 10, 528: 28, 576: 24, 640: 14, 768: 12,
}


def _flags(tags):
    if "water" in tags:
        return 16
    if "wetland" in tags:
        return 64
    if "rock" in tags or "vegetation" in tags or "farm" in tags:
        return 128
    return 256 if "soil" in tags else 0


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
    return table[_flags(tags) | (512 if wet else 0)]


def _target(start, goal, radius):
    # Beyond the square, clipping an axis removes a constant distance from
    # every cell. Subtract it from the waypoint radius too.
    dx, dy = goal.x - start.x, goal.y - start.y
    if max(abs(dx), abs(dy)) > 40:
        dx, dy = max(-40, min(40, dx)), max(-40, min(40, dy))
        radius = abs(dx) + abs(dy) - 24
    return 40 + dx, 40 + dy, radius


class _Estimates:
    """Predictions only. No loading, cache reordering, or live movement calls."""
    def __init__(self, sim, table):
        world = getattr(sim, "world", None)
        self.world = world if type(world) is World and CHUNK_SIZE == 32 else None
        self.physical = getattr(sim, "settlement_physicalization", None)
        if type(self.physical) is not SettlementPhysicalizationSystem:
            self.physical = None
        if self.world:
            registry = self.world.registry
            terrains = [registry.terrain(tid) for tid in registry.terrain_ids]
            self.prices = [[table[_flags(t.tags) | wet] if t.passable else 0 for t in terrains]
                           for wet in (0, 512)]
        self._terrain = lru_cache(maxsize=48)(self._seed)
        self.projected = {}

    def chunk(self, cx, cy, wet):
        # Spatial projections contain two independent byte maps. Corrections
        # may refine a prediction but never change the validated live costs.
        pair = self.projected.get((cx, cy))
        return pair[wet] if pair is not None else self._terrain(cx, cy, wet)

    def _seed(self, cx, cy, wet):
        if self.world is None:
            return bytearray([10]) * 1024
        chunk = self.world.cache.peek(ChunkKey(cx, cy, 0))
        if chunk is None:
            return bytearray(1024)
        prices = self.prices[wet]
        costs = bytearray(map(prices.__getitem__, chunk.terrain))
        physical = self.physical
        if physical and not self.projected:
            pieces = physical.registry.settlement_pieces
            for i in range(1024):
                cell = physical._cells.get((32 * cx + i % 32, 32 * cy + i // 32))
                if cell:
                    piece = pieces.get(cell.structure_piece_id or cell.fixture_piece_id)
                    if cell.structure_id in physical._shells or (piece and not piece.passable):
                        costs[i] = 0
                    elif cell.road_ids and costs[i] not in (0, 28):
                        costs[i] = 8
        return costs

    def window(self, left, top, wet, occupied, merging):
        # One byte per estimate, padded to a whole number of ABI words.
        data = bytearray(6564)
        for cy in range(top // 32, (top+80) // 32 + 1):
            y = 32 * cy - top
            for cx in range(left // 32, (left+80) // 32 + 1):
                x = 32 * cx - left
                source = self.chunk(cx, cy, wet)
                start, stop = max(x, 0), min(x+32, 81)
                for row in range(max(y, 0), min(y+32, 81)):
                    a, b = row * 81, (row-y) * 32 - x
                    data[a+start:a+stop] = source[b+start:b+stop]
        for x, y in occupied:
            if left <= x <= left+80 and top <= y <= top+80:
                data[x-left + 81*(y-top)] = 0
        for point in merging:
            if len(point) == 2 and all(type(c) is int for c in point):
                x, y = point
                if left <= x <= left+80 and top <= y <= top+80:
                    i = x-left + 81*(y-top)
                    if data[i]:
                        data[i] = min(255, data[i]+6)
        return data


def _geometry(scope, sim, verify):
    """Reuse only the revisioned plan. Changes to live doors and builds always win."""
    physical = getattr(sim, "settlement_physicalization", None)
    building = getattr(sim, "building", None)
    security = getattr(sim, "property_security", None)
    if (type(physical) is not SettlementPhysicalizationSystem or type(building) is not BuildingSystem
            or type(security) is not PropertySecuritySystem or building.settlement_overlay is not physical
            or security.physicalization is not physical or building.state is not sim.state
            or "passable" in vars(building) or "blocks_actor" in vars(security)):
        return
    state = sim.state
    clears = physical.clears_natural_feature
    passable = building.passable
    blocks = security.blocks_actor

    @lru_cache(maxsize=8192)
    def clearance(revision, p):
        return clears(p)

    @lru_cache(maxsize=8192)
    def layout(revision, p):
        return physical.passable(p, True), physical.door_at(p) is not None

    def terrain_clear(pos):
        if type(pos) is not WorldPos:
            return clears(pos)
        answer = clearance(physical.revision, pos)
        if verify and answer != clears(pos):
            raise AssertionError(f"outdoor terrain clearance mismatch at {pos}")
        return answer

    def passage(pos, world_passable=True):
        if type(pos) is not WorldPos or pos.z or not world_passable or state.homesteads:
            return passable(pos, world_passable)
        key = walking.pos_key(pos.x, pos.y, pos.z)
        if key in state.structures or key in state.containers:
            return passable(pos, world_passable)
        answer = layout(physical.revision, pos)[0]
        if verify and answer != passable(pos, world_passable):
            raise AssertionError(f"outdoor layout mismatch at {pos}")
        return answer

    def locked(pos, actor_uid, minute=None):
        if type(pos) is not WorldPos or pos.z or state.homesteads or layout(physical.revision, pos)[1]:
            return blocks(pos, actor_uid, minute)
        if verify and blocks(pos, actor_uid, minute):
            raise AssertionError(f"outdoor actor lock mismatch at {pos}")
        return False

    scope.enter_context(patch.object(physical, "clears_natural_feature", terrain_clear))
    scope.enter_context(patch.object(building, "passable", passage))
    scope.enter_context(patch.object(security, "blocks_actor", locked))


def _decode(values, target, known=None, prices=None):
    if len(values) != 5002 or not 0 <= values[0] <= 4000 or not 0 <= values[1] <= 1000:
        raise ValueError("invalid outdoor record lengths")
    return _decode_trace(values[2:2 + values[0]], values[4002:4002 + values[1]], target, known, prices)


def _decode_trace(trace, reversed_path, target, known, prices):
    path = list(reversed(reversed_path))
    compact = known is not None
    if compact and trace and not (trace[-1] & _END):
        raise ValueError("incomplete outdoor expansion")
    costs = {v % 8192: (v & ~_END) // 8192 for v in trace}
    if (len(costs) != len(trace) or _CENTER in costs or (known and not costs.keys().isdisjoint(known))
            or any(i >= _CELLS or not 0 <= c <= 1024 or (prices is not None and prices[i] != c)
                   for i, c in costs.items())):
        raise ValueError("invalid outdoor probes")
    gx, gy, radius = target
    if abs(gx - 40) + abs(gy - 40) <= radius:
        if costs or path != [_CENTER]:
            raise ValueError("invalid stationary route")
    elif not known and [v % 8192 for v in trace[:4]] != [3281, 3279, 3361, 3199]:
        raise ValueError("invalid initial expansion")
    elif compact and not known and (any(v & _END for v in trace[:3]) or not (trace[3] & _END)):
        raise ValueError("invalid initial sibling group")
    if path:
        if (path[0] != _CENTER or len(set(path)) != len(path)
                or abs(path[-1] % 81 - gx) + abs(path[-1] // 81 - gy) > radius):
            raise ValueError("invalid outdoor endpoints")
        for a, b in zip(path, path[1:]):
            step = known[b] if known and b in known else costs.get(b, 0)
            if step < 8 or abs(a % 81 - b % 81) + abs(a // 81 - b // 81) != 1:
                raise ValueError("invalid outdoor step")
    return costs, path


@contextmanager
def outdoor_batches(sim, client, verify=False):
    """Only the game resolves permissions. Blood owns all supported A* passes."""
    original = ai.local_path
    plan = sim.npcs._plan_walk
    ground = walking.ground_cost
    traffic = walking.traffic
    weather = walking.wet_ground
    stats = dict(batches=0, verified=0, errors=0, fallback=0, corrected=0, dll_ns=0, probes=0,
                 sent=0, baseline=0, changes=0, passes=0, max_passes=0,
                 groups=0, predicted=0, grouped=0, discarded=0, oversize=0)
    disabled = False
    planning = wet = False
    occupied = merging = ()
    pending = {}
    walker = None
    indexed = getattr(sim.npcs, "_indexed_tick_npcs", None)
    try:
        table, ns = client.simulation("ws_outdoor_v1", array("i", [8]), array("i", [0]), 1024)
        if len(table) != 1024 or any(table[i] != cost for i, cost in _WALKING_SLOTS.items()):
            raise ValueError("invalid terrain movement costs")
        stats["dll_ns"] += ns
        estimates = _Estimates(sim, table)
    except _ERRORS:
        if verify:
            raise
        stats["errors"] += 1
        disabled = True

    def movement(state, physical, pos, tags, crossing, wet=False):
        if disabled or state is not sim.state or pos.z or walking.ROAD_COST != 8:
            return ground(state, physical, pos, tags, crossing, wet)
        return _ground(table, state, physical, pos, tags, crossing, wet)

    def occupants(state, actors, origin, radius, walker=""):
        nonlocal occupied, merging
        result = traffic(state, actors, origin, radius, walker)
        if planning and actors is sim.npcs and radius == 40:
            occupied, merging = result
        return result

    def moisture(building, start, minute):
        nonlocal wet
        result = weather(building, start, minute)
        if planning:
            wet = bool(result)
        return result

    def tick(actors, minute=None):
        nonlocal pending, disabled
        previous, pending = pending, {}
        try:
            if not disabled:
                try:
                    pending = forecast(actors, sim, minute, estimates, client, stats, _target, _decode_trace)
                except _ERRORS:
                    if verify:
                        raise
                    disabled = True
                    stats["errors"] += 1
            yield from indexed(actors, minute)
        finally:
            stats["discarded"] += len(pending)
            pending = previous

    @lru_cache(maxsize=8192)
    def position(x, y):
        return WorldPos(x, y)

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
        params = array("i", (0, 0, *target, 0))
        prediction = pending.pop(walker, None)
        if prediction is not None and prediction[:3] != (start, goal, target):
            stats["discarded"] += 1
            prediction = None
        data = prediction[3] if prediction is not None else estimates.window(left, top, wet, occupied, merging)
        entry = {}

        def point(i):
            return position(left + i % 81, top + i // 81)

        def fallback():
            # A failure can occur after live reads. Never issue them twice.
            def rest(p):
                i = p.x - left + (p.y - top) * 81
                return entry[i] if i in entry else is_passable(p)
            stats["fallback"] += 1
            return original(start, goal, rest, max_nodes, **options)

        # Bound IPC even for cold, highly dynamic maps. The Python reference
        # can always finish from this request's exact probe snapshot.
        for turn in range(64):
            if not turn and prediction is not None:
                trace, costs, path = prediction[4:]
                stats["grouped"] += 1
            else:
                params[5] = len(entry)
                rows = array("i")
                rows.frombytes(data)
                if sys.byteorder != "little":
                    rows.byteswap()
                try:
                    values, ns = client.simulation("ws_outdoor_v1", params, rows, 5002)
                    costs, path = _decode(values, target, entry, data)
                except _ERRORS:
                    if verify:
                        raise
                    disabled = True
                    stats["errors"] += 1
                    return fallback()
                trace = values[2:]
                stats["dll_ns"] += ns
                stats["passes"] += 1
                stats["sent"] += 14 + 24 + 8 + 4 * (len(rows) + 2 + len(costs) + len(path))
            changed = False
            # Siblings in one expansion cannot affect each other's first probe.
            # Stop before the next expansion if any entry cost changed.
            for word, i in zip(trace, costs):
                p = point(i)
                step = entry[i] = is_passable(p)
                if step != data[i]:
                    if type(step) is not int or not 0 <= step <= 255:
                        return fallback()
                    changed = True
                    stats["changes"] += 1
                    data[i] = step
                    if (p.x, p.y) not in occupied and (p.x, p.y) not in merging:
                        chunk = estimates.chunk(p.x // 32, p.y // 32, wet)
                        chunk[p.x % 32 + 32 * (p.y % 32)] = step
                if changed and word & _END:
                    break
            if not changed:
                break
            if estimates.projected or prediction is not None:
                # The first visit to a cold street may supply a complete new
                # projection. Refresh the unobserved cells together, keeping
                # every exact read from this request (including occupancy).
                data = estimates.window(left, top, wet, occupied, merging)
                for i, step in entry.items():
                    data[i] = step
        else:
            return fallback()
        stats["batches"] += 1
        stats["corrected"] += turn > 0
        stats["max_passes"] = max(stats["max_passes"], turn + 1)
        stats["baseline"] += 14 + 20 + 8 + 4 * (_CELLS + 5002)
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
        nonlocal planning, occupied, merging, wet, walker
        previous = planning, occupied, merging, wet, walker
        planning = True
        walker = id(args[0] if args else kwargs.get("npc"))
        try:
            return plan(*args, **kwargs)
        finally:
            planning, occupied, merging, wet, walker = previous

    with ExitStack() as scope:
        if not disabled:
            _geometry(scope, sim, verify)
            scope.enter_context(patch.object(sim.npcs, "_walk_predictions", estimates.projected, create=True))
            if indexed:
                scope.enter_context(patch.object(sim.npcs, "_indexed_tick_npcs", tick))
        scope.enter_context(patch.object(sim.npcs, "_plan_walk", walk))
        scope.enter_context(patch.object(ai, "local_path", search))
        scope.enter_context(patch.object(walking, "ground_cost", movement))
        scope.enter_context(patch.object(walking, "traffic", occupants))
        scope.enter_context(patch.object(walking, "wet_ground", moisture))
        yield stats
