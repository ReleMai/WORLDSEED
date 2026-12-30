"""Sparse regional links and the bounded, opacity-free geometry of local sight."""
from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from unittest.mock import patch

from worldseed.systems.route_planner import RoutePlanner


@contextmanager
def route_batches(native, generator):
    neighbors = RoutePlanner._nearby_candidates
    select = RoutePlanner._choose_sparse

    def nearby(planner, rows):
        if generator is not None and planner.world.generator is not generator:
            return neighbors(planner, rows)
        n = len(rows)
        if not n:
            return []
        if n > 4096 or len({s.uid for s in rows}) != n:
            native.fallback()
            return neighbors(planner, rows)
        # Input is already UID-sorted by _candidate_edges. The original rank
        # breaks equal-distance ties, independently of spatial iteration order.
        cells = sorted((int(s.region_y), int(s.region_x), i) for i, s in enumerate(rows))
        values = native.run("routes", (14,), [v for row in cells for v in row], 4 * n)
        if values is None:
            return neighbors(planner, rows)
        result = []
        for i, a in enumerate(rows):
            candidates = []
            for entry in values[i*4:i*4+4]:
                if entry >= 0:
                    distance, rank = divmod(entry, n)
                    candidates.append((distance, rows[rank].uid, rows[rank]))
            result.append((a, candidates))
        if native.verify:
            native.check("regional route neighbors", result, list(neighbors(planner, rows)))
        return result

    def backbone(planner, rows, candidates):
        if generator is not None and planner.world.generator is not generator:
            return select(planner, rows, candidates)
        if not candidates:
            return []
        index = {s.uid: i for i, s in enumerate(rows)}
        n = len(rows)
        if n > 4096 or len(index) != n or len(candidates) > 4 * n:
            native.fallback()
            return select(planner, rows, candidates)
        edges = [index[endpoint.uid] for edge in candidates for endpoint in edge[3:5]]
        words = 1 + len(edges) + n * 2
        values = native.run("routes", (15, n), edges, words)
        if values is None:
            return select(planner, rows, candidates)
        chosen = [candidates[i] for i in values[1:1+values[0]]]
        if native.verify:
            native.check("regional route backbone", chosen, select(planner, rows, candidates))
        return chosen

    with (patch.object(RoutePlanner, "_nearby_candidates", nearby),
          patch.object(RoutePlanner, "_choose_sparse", backbone)):
        yield


@contextmanager
def discovery_geometry(native):
    """No terrain read-ahead. The regular visibility loop still stops at the first opaque cell."""
    from worldseed.sim.engine import Simulation

    original_circle = Simulation._discovery_offsets
    original_ray = Simulation._sight_offsets

    @lru_cache(maxsize=1)
    def geometry():
        values = native.run("discovery", (16,), (16,), 1089 * 17)
        if values is None:
            return None
        points = tuple((i % 33 - 16, i // 33 - 16) for i in range(1089))
        rays = []
        for a in range(0, len(values), 17):
            rays.append(tuple(points[i] for i in values[a+2:a+2+values[a+1]]))
        circles = [tuple(pt for pt, d in zip(points, values[::17]) if d <= radius * radius)
                   for radius in range(17)]
        if native.verify:
            native.check("discovery geometry", (circles, rays),
                         ([original_circle(radius) for radius in range(17)],
                          [original_ray(*pt) for pt in points]))
        return circles, rays

    def circle(radius):
        grid = geometry()
        if grid is None or not 0 <= radius <= 16:
            return original_circle(radius)
        return grid[0][radius]

    @lru_cache(maxsize=1089)
    def ray(dx, dy):
        grid = geometry()
        if grid is None or abs(dx) > 16 or abs(dy) > 16:
            return original_ray(dx, dy)
        return grid[1][(dy + 16)*33 + dx + 16]

    with (patch.object(Simulation, "_discovery_offsets", staticmethod(circle)),
          patch.object(Simulation, "_sight_offsets", staticmethod(ray))):
        yield
