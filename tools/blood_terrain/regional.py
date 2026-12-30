"""Benchmark-only sparse terrain hints for the existing regional planners."""
from __future__ import annotations

from contextlib import contextmanager
from time import perf_counter_ns
from unittest.mock import patch

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.world.environmental_fields import RELIEF_RADIUS, SAMPLE_RADIUS
from worldseed.world.generator import WorldGenerator
from worldseed.world.region_blocks import REGION_SIZE, RegionBlockPlanner
from worldseed.world.regional_civilization import RegionalCivilizationPlanner


def _cross(x, y, radii=(SAMPLE_RADIUS, RELIEF_RADIUS)):
    yield x, y
    for r in radii:
        yield x - r, y
        yield x + r, y
        yield x, y - r
        yield x, y + r


def _square(x, y, radius):
    for dy in (-radius, 0, radius):
        for dx in (-radius, 0, radius):
            yield x + dx, y + dy


def _coarse(seed, rx, ry, prepared):
    # Predict only the query coordinates. The planner still draws and ranks
    # its own sites. A changed rule simply misses the grid and reads Python.
    for gy in range(1, 7):
        for gx in range(1, 7):
            x = rx * REGION_SIZE + 54 + gx * 58 + hash_u64(seed, "civil-site-x", rx, ry, gx, gy) % 37 - 18
            y = ry * REGION_SIZE + 54 + gy * 58 + hash_u64(seed, "civil-site-y", rx, ry, gx, gy) % 37 - 18
            if prepared:
                yield from _cross(x, y)
            else:
                # Provisional sites check land at the nine foundation probes.
                yield from _square(x, y, 12)


def _finalists(candidates):
    # All six coarse sites need a foundation check. Only one gets refined.
    # Anticipate the full refinement stencil for the first two plausible
    # winners. This bounds the request at (2*80 + 4*16) * 9 = 2016 points.
    for rank, row in enumerate(sorted(candidates, reverse=True)[:6]):
        if row[0] <= 0:
            break
        x, y = row[5:7]
        for u, v in _square(x, y, 18):
            if rank < 2 or (u, v) == (x, y):
                for a, b in _square(u, v, 12):
                    if (a, b) != (x, y):
                        yield from _cross(a, b)
            else:
                yield from _cross(u, v)


def _region(rx, ry, prepared):
    x, y = rx * REGION_SIZE, ry * REGION_SIZE
    for gy in range(1, 6):
        for gx in range(1, 6):
            yield x + gx * REGION_SIZE // 6, y + gy * REGION_SIZE // 6
    if not prepared:
        return
    # Shore currents use cardinal probes 24 cells away. Road footings
    # evaluate environmental fields on both sides of the region boundary.
    for offset in range(32, REGION_SIZE, 32):
        for a, b, dx, dy in ((x, y + offset, -1, 0), (x + REGION_SIZE - 1, y + offset, 1, 0),
                             (x + offset, y, 0, -1), (x + offset, y + REGION_SIZE - 1, 0, 1)):
            yield from _cross(a, b, (SAMPLE_RADIUS, 24, RELIEF_RADIUS))
            if 64 <= offset <= REGION_SIZE - 64:
                yield from _cross(a + dx, b + dy)


@contextmanager
def regional_batches(gen, verify=False):
    """Expose a temporary sparse grid for each uncached planning stage."""
    stats = dict(points=0, batches=0, batch_ns=0, dll_ns=0)
    if gen.version not in (8, 9):
        yield stats
        return
    reference = WorldGenerator(gen.world_seed, gen.registry, version=gen.version) if verify else None

    def prepared(rx, ry):
        # A 512-cell region fits wholly inside a single 1024-cell domain.
        hydro = gen.hydrology
        return hydro is not None and hydro.cached_domain(
            *hydro.domain_for_world(rx * REGION_SIZE, ry * REGION_SIZE)
        ) is not None

    @contextmanager
    def grid_for(hints):
        start = perf_counter_ns()
        points = tuple(dict.fromkeys(hints))
        if not points:
            yield
            return
        grid = gen.sample_batch.sparse(gen, points)
        stats["batch_ns"] += perf_counter_ns() - start
        stats["dll_ns"] += grid.dll_ns
        stats["points"] += len(points)
        stats["batches"] += 1
        if reference is not None:
            for x, y in points:
                pos = WorldPos(x, y)
                expected = reference.landform_at(pos), reference.climate_at(pos), reference.sample_fields(pos)
                if (grid.land(x, y), grid.climate(x, y), grid.fields(x, y)) != expected:
                    raise AssertionError(f"Regional sample mismatch at {pos}")
        previous = gen.grid
        try:
            gen.grid = grid
            yield
        finally:
            gen.grid = previous

    raw = RegionalCivilizationPlanner._raw
    fit = RegionalCivilizationPlanner._fit_candidates
    generate = RegionBlockPlanner._generate

    def coarse(planner, rx, ry):
        if planner.generator is not gen or planner.version < 11 or (rx, ry) in planner._raw_cache:
            return raw(planner, rx, ry)
        with grid_for(_coarse(planner.seed, rx, ry, prepared(rx, ry))):
            return raw(planner, rx, ry)

    def finalists(planner, key, candidates):
        if planner.generator is not gen or planner.version < 11 or not prepared(*key):
            return fit(planner, key, candidates)
        with grid_for(_finalists(candidates)):
            return fit(planner, key, candidates)

    def region(planner, rx, ry):
        if planner.generator is not gen or planner.version < 11:
            return generate(planner, rx, ry)
        with grid_for(_region(rx, ry, prepared(rx, ry))):
            return generate(planner, rx, ry)

    with (patch.object(RegionalCivilizationPlanner, "_raw", coarse),
          patch.object(RegionalCivilizationPlanner, "_fit_candidates", finalists),
          patch.object(RegionBlockPlanner, "_generate", region)):
        yield stats
