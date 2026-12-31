"""Apply the Blood grid solver to ocean approaches during shipping preparation."""
from contextlib import contextmanager
from unittest.mock import patch

from tools.blood_terrain.worker import MAX_POINTS
from worldseed.systems.ocean_routes import chart_path


@contextmanager
def seaway_batches(sim, client, verify=False):
    stats = dict.fromkeys(("batches", "verified", "errors", "fallback", "dll_ns", "nodes", "tiles"), 0)
    routes = getattr(getattr(sim, "route_planner", None), "ocean", None)
    if routes is None:
        yield stats
        return

    def solve(width, height, start, goal, costs):
        if stats["errors"]:
            stats["fallback"] += 1
            return chart_path(width, height, start, goal, costs)
        try:
            path, ns = client.roads(width, height, start, goal, costs)
            if path and (path[0] != start or path[-1] != goal or len(set(path)) != len(path)
                         or any(type(i) is not int or not 0 <= i < len(costs) or not costs[i] for i in path)
                         or any(abs(a % width - b % width) + abs(a // width - b // width) != 1
                                for a, b in zip(path, path[1:]))):
                raise ValueError("invalid ocean path")
        except (OSError, EOFError, RuntimeError, ValueError, TypeError):
            stats["errors"] += 1
            if verify:
                raise
            stats["fallback"] += 1
            return chart_path(width, height, start, goal, costs)
        if verify:
            if path != chart_path(width, height, start, goal, costs):
                raise AssertionError("Blood ocean path mismatch")
            stats["verified"] += 1
        stats["batches"] += 1
        stats["dll_ns"] += ns
        stats["nodes"] += len(costs)
        return path

    python_elevations = routes.elevations

    def elevations(cells):
        if not cells:
            return ()
        if stats["errors"] or any(abs(x) > 10**9 or abs(y) > 10**9 for x, y in cells):
            stats["fallback"] += 1
            return python_elevations(cells)
        result = []
        for i in range(0, len(cells), MAX_POINTS):
            points = cells[i:i + MAX_POINTS]
            try:
                grid = client.sparse(routes.world.generator, points)
                heights = tuple(grid.land(x, y).elevation for x, y in points)
                if any(not 0 <= h <= 65535 for h in heights):
                    raise ValueError("invalid sea floor elevation")
            except (OSError, EOFError, RuntimeError, ValueError, TypeError, IndexError):
                stats["errors"] += 1
                if verify:
                    raise
                stats["fallback"] += 1
                return python_elevations(cells)
            if verify:
                if heights != python_elevations(points):
                    raise AssertionError("Blood ocean terrain mismatch")
                stats["verified"] += 1
            stats["batches"] += 1
            stats["tiles"] += len(points)
            stats["dll_ns"] += grid.dll_ns
            result.extend(heights)
        return result

    with patch.object(routes, "solve", solve), patch.object(routes, "elevations", elevations):
        yield stats
