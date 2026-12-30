"""Temporary planning grids for a single settlement physicalization pass."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from time import perf_counter_ns
from unittest.mock import patch

from tools.blood_terrain.living import PotentialSampler
from worldseed.core.coords import WorldPos
from worldseed.systems.route_planner import REGION_SIZE


class SiteSampler(PotentialSampler):
    """Return the same environment plus two independent base travel costs."""

    sites = True
    stride = 14

    def road_grid(self, bounds, route, python_cost):
        left, top, right, bottom = bounds
        width = right - left + 1
        costs = array("i", [0]) * (width * (bottom - top + 1))
        lane = 13 if route else 12
        for y in range(top // 64 * 64, bottom + 1, 64):
            for x in range(left // 64 * 64, right + 1, 64):
                domain = self._prepared(x, y)
                if domain is None:
                    return None
                block = self._block(domain, x, y)
                if block is None:
                    return None
                # Each 64x64 block is inside one 1024-cell drainage domain.
                values = array("i")
                values.frombytes(block[lane::self.stride].tobytes())
                lo, hi = max(left, x), min(right + 1, x + 64)
                for row in range(max(top, y), min(bottom + 1, y + 64)):
                    src = (row - y) * 64 + lo - x
                    dst = (row - top) * width + lo - left
                    costs[dst:dst + hi - lo] = values[src:src + hi - lo]
                # A prepared mouth can override a channel. The index is read
                # only, just as in the point sampler. Never prepare a missing one.
                if self.gen.coast_morphology_version >= 2:
                    mouths = self.gen.coastal_mouths
                    key = (domain.domain_x, domain.domain_y, domain.fingerprint)
                    _, buckets = mouths._indexes.get(key, ((), {}))
                    for by in (y, y + 32):
                        for bx in (x, x + 32):
                            if (bx // 32, by // 32) in buckets:
                                for py in range(max(top, by), min(bottom + 1, by + 32)):
                                    for px in range(max(left, bx), min(right + 1, bx + 32)):
                                        if mouths.at(WorldPos(px, py), domain, prepared_only=True):
                                            costs[(py - top) * width + px - left] = -1
        for i, cost in enumerate(costs):
            if cost == -1:
                costs[i] = python_cost(left + i % width, top + i // width) or 0
        return costs


class DetailedSiteSampler(SiteSampler):
    """Resolve lake edges, oxbow rings and gorge banks on the same 64-cell grid."""

    sites = 2

    def _water(self, domain, x, y):
        water = super()._water(domain, x, y)
        if water is None:
            return None
        # A 64-cell block spans at most three 48-cell interpolation intervals.
        ix, rx = divmod(x + 19031, 48)
        iy, ry = divmod(y - 7717, 48)
        lake = [self.gen._lattice_value("hydrology-lake-edge-v1", ix + i, iy + j)
                for j in range(4) for i in range(4)]
        return [rx, ry, *lake, *water]


def _route_bounds(start, goal, region):
    # Mirror RoutePlanner._local_path's fixed margin inside one active region.
    x, y = (v * REGION_SIZE for v in region)
    return (max(x, min(start[0], goal[0]) - 72), max(y, min(start[1], goal[1]) - 72),
            min(x + REGION_SIZE - 1, max(start[0], goal[0]) + 72),
            min(y + REGION_SIZE - 1, max(start[1], goal[1]) + 72))


@contextmanager
def road_batches(system, fields, verify=False):
    """Replace only uncached searches. Keep one unmodified grid per planner."""
    town, routes = system.skeleton_planner, system.route_planner
    original = town._path
    local = routes._local_path if routes is not None else None
    grids = {}
    stats = dict(roads=0, routes=0, grids=0, grid_cells=0, cells=0, fallback=0,
                 verified=0, verified_costs=0, batch_ns=0, dll_ns=0)

    def solve(start, goal, bounds, existing, blocked, route, reference):
        left, top, right, bottom = bounds
        width, height = right - left + 1, bottom - top + 1

        def inside(point):
            return left <= point[0] <= right and top <= point[1] <= bottom

        def index(point):
            return (point[1] - top) * width + point[0] - left

        if not (inside(start) and inside(goal) and width <= 512 and height <= 512):
            stats["fallback"] += 1
            return reference()
        then = perf_counter_ns()
        if route not in grids or grids[route][0] != bounds:
            python_cost = routes._local_cost if route else lambda x, y: town._road_cost(x, y, frozenset())
            base = fields.road_grid(bounds, route, python_cost)
            if base is None:
                stats["fallback"] += 1
                return reference()
            if verify:
                with (patch.object(fields.gen, "environmental_fields", fields.reference),
                      patch.object(town, "_env_cache", {})):
                    for i, value in enumerate(base):
                        x, y = left + i % width, top + i // width
                        expected = python_cost(x, y) or 0
                        if value != expected:
                            raise AssertionError(f"Road cost at {(x, y)}: {value} != {expected}")
                stats["verified_costs"] += len(base)
            grids[route] = bounds, base
            stats["grids"] += 1
            stats["grid_cells"] += len(base)
        costs = grids[route][1][:]
        for point in existing:
            if inside(point) and costs[index(point)]:
                costs[index(point)] = 3
        for point in blocked:
            if inside(point) and not (route and point in (start, goal)):
                costs[index(point)] = 0
        path, elapsed = fields.gen.sample_batch.roads(width, height, index(start), index(goal), costs)
        result = [(left + i % width, top + i // width) for i in path]
        stats["batch_ns"] += perf_counter_ns() - then
        stats["dll_ns"] += elapsed
        stats["routes" if route else "roads"] += 1
        stats["cells"] += len(result)
        if verify:
            # Re-run the actual Python heap, bypassing the batched sampler
            # and the town's memoized environmental reads.
            with patch.object(fields.gen, "environmental_fields", fields.reference), patch.object(town, "_env_cache", {}):
                expected = reference()
            if expected != result:
                raise AssertionError(f"Different road from {start} to {goal} in {bounds}")
            stats["verified"] += 1
        return result

    def street(start, goal, bounds, existing, blocked=frozenset()):
        return solve(start, goal, bounds, existing, blocked, False,
                     lambda: original(start, goal, bounds, existing, blocked))

    def corridor(start, goal, region, avoid=None):
        return solve(start, goal, _route_bounds(start, goal, region), (), avoid or (), True,
                     lambda: local(start, goal, region, avoid))

    with ExitStack() as stack:
        stack.enter_context(patch.object(town, "_path", street))
        if local:
            stack.enter_context(patch.object(routes, "_local_path", corridor))
        yield stats
