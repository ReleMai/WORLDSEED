"""Bounded port and sea corridor projection owned by the strategic RoutePlanner."""
from __future__ import annotations

from array import array
from dataclasses import dataclass, replace
from functools import lru_cache
import heapq

from worldseed.core.coords import WorldPos, chunk_origin, split_world
from worldseed.systems.state import pos_key
from worldseed.world.hydrology import HYDROLOGY_DOMAIN_NODES as NODES, HYDROLOGY_LATTICE_SPACING as STEP
from worldseed.world.landforms import SEA_LEVEL_REFERENCE as SEA
from worldseed.world.regional_plan import stable_plan_uid

Cell = tuple[int, int]
REACH = 96
RANGE = 1536
ORIGINS_PER_DAY = 8


@dataclass(frozen=True, slots=True)
class OceanLane:
    origin: str
    destination: str
    uid: str
    cells: tuple[Cell, ...]
    depth: int
    travel_minutes: int


def chart_path(width, height, start, goal, costs):
    """Reference for Blood's integer ws_roads_v1 grid search, including ties."""
    best = {start: 0}
    parent = {}
    queue = [(0, 0, start)]
    while queue:
        _, cost, node = heapq.heappop(queue)
        if cost != best[node]:
            continue
        if node == goal:
            path = [node]
            while node != start:
                node = parent[node]
                path.append(node)
            return path[::-1]
        x = node % width
        for nxt in (node - 1 if x else -1, node + 1 if x + 1 < width else -1,
                    node - width, node + width):
            if not 0 <= nxt < width * height or not costs[nxt]:
                continue
            trial = cost + costs[nxt]
            if trial < best.get(nxt, 2**31):
                best[nxt], parent[nxt] = trial, node
                estimate = abs(nxt % width - goal % width) + abs(nxt // width - goal // width)
                heapq.heappush(queue, (trial + 8 * estimate, trial, nxt))
    return []


def _distance(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _line(a, b):
    """Cardinal segment exclusive of a, inclusive of b."""
    dx = (b[0] > a[0]) - (b[0] < a[0])
    dy = (b[1] > a[1]) - (b[1] < a[1])
    return [(a[0] + i * dx, a[1] + i * dy) for i in range(1, _distance(a, b) + 1)]


def _without_loops(cells):
    """An approach may overlap the return leg from its nearest lattice node."""
    path = []
    seen = set()
    for cell in cells:
        if cell in seen:
            while path[-1] != cell:
                seen.remove(path.pop())
        else:
            seen.add(cell)
            path.append(cell)
    return tuple(path)


def _depth(generator, cell, elevation=None):
    """A conservative subset of ocean terrain. Exclude dry mouth deposits."""
    pos = WorldPos(*cell, 0)
    depth = SEA - (generator.landform_at(pos).elevation if elevation is None else elevation)
    if depth > 0 and generator.coast_morphology_version >= 2:
        hydro = generator.hydrology
        domain = hydro.cached_domain(*hydro.domain_for_world(*cell))
        mouth = generator.coastal_mouths.at(pos, domain, prepared_only=False)
        if mouth and mouth[0] in ("core:shore", "core:tidal_flat"):
            return 0
    return depth


def port_approach(gen, town):
    # Regional settlement anchor stays the same when a distant town materializes.
    hydro = getattr(gen, "hydrology", None)
    if getattr(gen, "version", 0) < 8 or hydro is None:
        return ()
    core = hydro.domain_for_world(*town)
    domain = hydro.cached_domain(*core)
    if domain is None:
        return ()
    x, y = town
    candidates = []
    for gy in range((y - REACH) // STEP, (y + REACH) // STEP + 1):
        for gx in range((x - REACH) // STEP, (x + REACH) // STEP + 1):
            node = gx * STEP, gy * STEP
            distance = _distance(town, node)
            if distance > REACH or hydro.domain_for_world(*node) != core:
                continue
            index = domain.global_index(gx, gy)
            if index is not None and domain.elevation[index] < SEA:
                candidates.append((distance, node))
    for _, node in sorted(candidates)[:8]:
        for corner in ((node[0], y), (x, node[1])):
            approach = _line(town, corner) + _line(corner, node)
            for i, cell in enumerate(approach):
                if _depth(gen, cell) > 0:
                    if all(_depth(gen, other) > 0 for other in approach[i + 1:]):
                        return tuple(approach[i:])
                    break
    return ()


class OceanRoutes:
    """Only realized towns and prepared drainage cores. No chunks or towns generated."""

    def __init__(self, world, state):
        self.world, self.state = world, state
        self.settlement_planner = None
        self.solve = chart_path
        # Session-local caches. Never retain a save through a global method cache.
        self._port = lru_cache(maxsize=128)(self._port)
        self._chart = lru_cache(maxsize=64)(self._chart)
        self._coverage = lru_cache(maxsize=64)(self._coverage)
        self._clear = lru_cache(maxsize=64)(self._clear)
        self._frontage = {}

    def elevations(self, cells):
        land = self.world.generator.landform_at
        return tuple(land(WorldPos(*cell, 0)).elevation for cell in cells)

    def _port(self, town):
        return port_approach(self.world.generator, town)

    def _chart(self, origin, destination, first, last):
        gen = self.world.generator
        hydro = gen.hydrology
        start, goal = first[-1], last[-1]
        ax, ay = start[0] // STEP, start[1] // STEP
        bx, by = goal[0] // STEP, goal[1] // STEP
        # The fixed rectangle of endpoint domains prevents unrelated exploration
        # or cache residency from changing the identity of an underway journey.
        x0 = max(min(ax, bx) - 12, min(ax, bx) // NODES * NODES)
        y0 = max(min(ay, by) - 12, min(ay, by) // NODES * NODES)
        x1 = min(max(ax, bx) + 13, (max(ax, bx) // NODES + 1) * NODES)
        y1 = min(max(ay, by) + 13, (max(ay, by) // NODES + 1) * NODES)
        width, height = x1 - x0, y1 - y0
        costs = array("i")
        for gy in range(y0, y1):
            for gx in range(x0, x1):
                domain = hydro.cached_domain(gx // NODES, gy // NODES)
                depth = SEA - domain.elevation[domain.global_index(gx, gy)]
                costs.append(0 if depth <= 0 else 8 + max(0, 8 - depth // 300))
        begin, end = (ay - y0) * width + ax - x0, (by - y0) * width + bx - x0
        depths = {cell: _depth(gen, cell) for cell in first + last}
        for _ in range(4):
            path = self.solve(width, height, begin, end, costs)
            if not path or len(path) > 160:
                return None
            legs = []
            previous_cell = start
            for previous, node in zip(path, path[1:]):
                target = ((x0 + node % width) * STEP, (y0 + node // width) * STEP)
                legs.append((previous if node == end else node, _line(previous_cell, target)))
                previous_cell = target
            # A wet-to-wet lattice edge can hide an island. Batch the exact
            # v8/v9 geological elevations and reuse them on a bounded detour.
            missing = [cell for _, leg in legs for cell in leg if cell not in depths]
            for cell, elevation in zip(missing, self.elevations(missing), strict=True):
                depths[cell] = _depth(gen, cell, elevation)
            cells = list(first)
            for avoid, leg in legs:
                if any(depths[cell] <= 0 for cell in leg):
                    if avoid == begin:
                        return None
                    costs[avoid] = 0
                    break
                cells.extend(leg)
            else:
                cells = _without_loops(cells + list(reversed(last[:-1])))
                if len(cells) < 2:
                    return None
                depth = min(5, 1 + sum(depths[c] for c in cells) // (len(cells) * 900))
                uid = stable_plan_uid("ocean-lane", origin, destination, cells)
                return OceanLane(origin, destination, uid, cells, depth, 60 + len(cells) - 1)
        return None

    def _eligible(self, town):
        if not town or town.population <= 0:
            return False
        gen = self.world.generator
        if getattr(gen, "version", 0) < 8 or not getattr(gen, "hydrology", None):
            return False
        hydro = gen.hydrology
        return hydro.cached_domain(*hydro.domain_for_world(town.x, town.y)) is not None

    def lane(self, origin, destination):
        towns = self.state.settlements
        a, b = sorted((origin, destination))
        if a == b or not self._eligible(towns.get(a)) or not self._eligible(towns.get(b)):
            return None
        start, goal = (towns[a].x, towns[a].y), (towns[b].x, towns[b].y)
        if _distance(start, goal) > RANGE:
            return None
        first, last = self._port(start), self._port(goal)
        if not first or not last:
            return None
        hydro = self.world.generator.hydrology
        ax, ay = hydro.domain_for_world(*start)
        bx, by = hydro.domain_for_world(*goal)
        for y in range(min(ay, by), max(ay, by) + 1):
            for x in range(min(ax, bx), max(ax, bx) + 1):
                if hydro.cached_domain(x, y) is None:
                    return None
        lane = self._chart(a, b, first, last)
        if not lane or origin == a:
            return lane
        return replace(lane, origin=b, destination=a, cells=lane.cells[::-1])

    def lanes(self):
        towns = self.state.settlements
        if len(towns) < 2:
            return ()
        buckets = {}
        for uid, town in towns.items():
            if town.population > 0:
                buckets.setdefault((town.x // RANGE, town.y // RANGE), []).append(uid)
        # Bound cold charts in very large saves. Rotate the origins, never the
        # destinations of an existing voyage. Each partner also gets a return.
        origins = sorted(towns)
        start_index = self.state.clock_minute // 1440 * ORIGINS_PER_DAY % len(origins)
        if len(origins) > ORIGINS_PER_DAY:
            origins = (origins + origins)[start_index:start_index + ORIGINS_PER_DAY]
        routes = {}
        for a in origins:
            start = towns[a].x, towns[a].y
            if not self._eligible(towns[a]) or not self._port(start):
                continue
            x, y = start[0] // RANGE, start[1] // RANGE
            near = heapq.nsmallest(6, ((_distance(start, (towns[b].x, towns[b].y)), b)
                                       for i in range(x - 1, x + 2) for j in range(y - 1, y + 2)
                                       for b in buckets.get((i, j), ()) if b != a))
            attempts = 0
            for distance, b in near:
                if distance > RANGE or attempts >= 2:
                    break
                if not self._eligible(towns[b]) or not self._port((towns[b].x, towns[b].y)):
                    continue
                attempts += 1
                if (a, b) not in routes and (lane := self.lane(a, b)):
                    routes[a, b] = lane
                    routes[b, a] = self.lane(b, a)
        return tuple(routes[key] for key in sorted(routes))

    def _coverage(self, lane):
        positions = {WorldPos(x, y, 0) for x, y in lane.cells}
        chunks = {split_world(p)[0] for p in positions}
        footprint = {pos_key(p.x, p.y, 0) for p in positions}
        return positions, chunks, footprint

    def _clear(self, lane, revision):
        # Terrain revisions also cover unrelated mining. Recheck sparse deltas,
        # without reprojection or loading any of the intervening terrain chunks.
        load = self.world.delta_source.load_chunk_deltas
        positions, chunks, footprint = self._coverage(lane)
        dirty = self.world.dirty_tiles
        water = ("core:ocean_", "core:estuary_")
        for pos in dirty.keys() & positions:
            if not dirty[pos].startswith(water):
                return None
        for key in chunks:
            for (lx, ly), tid in load(key).items():
                pos = chunk_origin(key).moved(lx, ly)
                if pos in positions and pos not in dirty and not tid.startswith(water):
                    return None
        return footprint

    def _access(self, uid, shore):
        prepared = self.settlement_planner.read_prepared(uid)
        if prepared is None:
            return True
        # A natural landing remains usable until fitted with a physical quay.
        # Once built, its condition is authoritative even for distant trade.
        if getattr(getattr(prepared, "plan", None), "version", 0) >= 21:
            dock = next((s for s in prepared.structures if s.function == "dock"), None)
            if dock and (dock.destroyed or dock.condition <= 0):
                return False
        # Generated street IDs encode geometry. Cache the nearest road index
        # while reading live condition from the current projection on every call.
        roads = prepared.roads
        signature = shore, tuple(road.uid for road in roads)
        last, index = self._frontage.get(uid, (None, None))
        if signature != last:
            nearest = min(((min(_distance(p, shore) for p in road.polyline), road.uid, i)
                           for i, road in enumerate(roads) if road.polyline), default=None)
            index = nearest[2] if nearest and nearest[0] <= REACH else None
            if len(self._frontage) >= 128:
                self._frontage.pop(next(iter(self._frontage)))
            self._frontage[uid] = signature, index
        if index is None:
            return False
        road = roads[index]
        infra = self.state.route_infrastructure.get(road.route_id)
        return not road.blocked and road.condition > 0 and (not infra or (not infra.blocked and infra.condition > 0))

    def open(self, lane):
        for uid, shore in ((lane.origin, lane.cells[0]), (lane.destination, lane.cells[-1])):
            if not self._eligible(self.state.settlements.get(uid)):
                return False
            if self.settlement_planner and not self._access(uid, shore):
                return False
        footprint = self._clear(lane, self.world.revision)
        # A player skiff may move between checks without terrain revision.
        return footprint is not None and self.state.structures.keys().isdisjoint(footprint)
