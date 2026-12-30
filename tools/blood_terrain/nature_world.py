"""Whole-window drainage and bounded regional opportunity scoring."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from worldseed.core.rng import hash_u64
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.regional_civilization import RegionalCivilizationPlanner


_ARCHETYPES = ("frontier", "river_market", "mining", "forest", "fishing", "agrarian")
_RANKS = ("homestead", "hamlet", "village", "town", "city")


@contextmanager
def world_batches(native, generator):
    solve = HydrologyGenerator._resolve_grid
    score = RegionalCivilizationPlanner._score_points
    fit = RegionalCivilizationPlanner._fit_rows
    compete = RegionalCivilizationPlanner._competition

    def drainage(planner, elevation, moisture, runoff, width, height, ox, oy, progress=None):
        args = planner, elevation, moisture, runoff, width, height, ox, oy
        if generator is not None and planner.world_generator is not generator:
            return solve(*args, progress)
        n = width * height
        if (width < 2 or height < 2 or n > 240000 // 7 or planner.version not in (1, 2)
                or min(elevation) < 0 or max(elevation) > 65535
                or min(moisture) < 0 or max(moisture) > 65535
                or min(runoff) < 1 or max(runoff) > 12):
            native.fallback()
            return solve(*args, progress)

        # Boundary IDs stay in the original global-coordinate RNG namespace.
        # The interior is solved as one shared window, never per-domain.
        basin = [0] * n
        outlets = []
        for y in range(height):
            for x in (range(width) if y in (0, height - 1) else (0, width - 1)):
                gx, gy = ox + x, oy + y
                uid = (hash_u64(planner.seed, "hydrology-basin-v1", planner.version, gx, gy) & 0x7fffffff) or 1
                basin[y * width + x] = uid
                outlets.append((gx, gy, uid))

        values = native.run("hydrology", (1, width, height, planner.version),
                            elevation + moisture + runoff + basin, 7 * n)
        if values is None:
            return solve(*args, progress)
        planes = [list(values[i:i+n]) for i in range(0, 7*n, n)]
        planes.insert(5, sorted(outlets))
        result = tuple(planes)
        if native.verify:
            native.check("hydrology", result, solve(*args))
        if progress:
            progress(2, 5, "deriving drainage and climate-driven discharge")
            progress(3, 5, "labeling watersheds, headwaters and river hierarchy")
        return result

    def sites(planner, points):
        if generator is not None and planner.generator is not generator:
            return score(planner, points)
        # Read prepared geography exactly once, in the planner's original order.
        terms = [planner._site_terms(x, y) for x, y in points]
        rows = [v for row in terms if row is not None for v in row]

        def reference():
            return [planner._score_terms(row) for row in terms]

        if not rows:
            return reference()
        if min(rows) < 0 or max(rows) > 1000:
            native.fallback()
            return reference()
        values = native.run("regional", (2, planner.version), rows, len(rows) // 2)
        if values is None:
            return reference()
        result = []
        i = 0
        for row in terms:
            if row is None:
                result.append((0, "frontier", 0, 0, 0))
            else:
                result.append((values[i], _ARCHETYPES[values[i+1]], *values[i+2:i+5]))
                i += 5
        if native.verify:
            native.check("regional", result, reference())
        return result

    def foundations(planner, rows, samples):
        if generator is not None and planner.generator is not generator:
            return fit(planner, rows, samples)
        candidates = [row for row in rows if row[0] > 0]
        if not candidates:
            return []
        data = []
        for row in candidates:
            data.append(row[0])
            for sample in planner._foundation_samples(row[5], row[6], samples):
                data.extend(sample)
        # The original method reuses the nine samples from this exact map.
        if len(candidates) > 6 or min(data) < 0 or max(data) > 1000:
            native.fallback()
            return fit(planner, rows, samples)
        values = native.run("regional", (9,), data, len(candidates))
        if values is None:
            return fit(planner, rows, samples)
        result = [(value, *row[1:]) for value, row in zip(values, candidates) if value >= 0]
        if native.verify:
            native.check("regional foundation", result, fit(planner, rows, samples))
        return result

    def competition(planner, key, raw, neighbors):
        if generator is not None and planner.generator is not generator:
            return compete(planner, key, raw, neighbors)
        if len(neighbors) != 8:
            native.fallback()
            return compete(planner, key, raw, neighbors)
        center = raw["score"], raw["route"], raw["crossing"]
        roll = (hash_u64(planner.seed, "civil-cluster", *key) % 100
                if center[0] >= 68 and center[1] >= 58 else 100)
        rows = list(center)
        x, y = raw["anchor"]
        for row in neighbors:
            priority = row["score"], row["route"], row["crossing"]
            dx, dy = row["anchor"][0] - x, row["anchor"][1] - y
            tie = (planner.version >= 11 and priority == center
                   and hash_u64(planner.seed, "civil-spacing-tie", *row["anchor"])
                   > hash_u64(planner.seed, "civil-spacing-tie", x, y))
            rows.extend((*priority, dx, dy, int(tie)))
        values = native.run("regional", (10, planner.version, raw["carrying"], roll), rows, 3)
        if values is None:
            return compete(planner, key, raw, neighbors)
        morphology = planner._MORPHOLOGY.get(raw["archetype"], "organic")
        result = bool(values[0]), _RANKS[values[1]], morphology, bool(values[2])
        if native.verify:
            native.check("regional competition", result, compete(planner, key, raw, neighbors))
        return result

    with (patch.object(HydrologyGenerator, "_resolve_grid", drainage),
          patch.object(RegionalCivilizationPlanner, "_score_points", sites),
          patch.object(RegionalCivilizationPlanner, "_fit_rows", foundations),
          patch.object(RegionalCivilizationPlanner, "_competition", competition)):
        yield
