"""Bounded forestry and field planning on the authoritative profession system."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, nullcontext
from unittest.mock import patch

from worldseed.world.generator import WorldGenerator


def _plots(system, skeleton, cells):
    if not 1 <= len(cells) <= 65536 or len(skeleton.pieces) > 240000:
        return None
    xs, ys = zip(*cells)
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    width = x1 - x0 + 1
    size = width * (y1 - y0 + 1)
    if size > 65536:
        return None
    rows = array("i", ((y - y0) * width + x - x0 for x, y in cells))
    definitions = system.registry.settlement_pieces
    for piece in skeleton.pieces:
        # Most pieces in a city are nowhere near this crop's parcels.
        x, y = int(piece.x), int(piece.y)
        if x0 <= x <= x1 and y0 <= y <= y1:
            definition = definitions.get(piece.piece_id)
            if definition is not None and (not definition.passable or getattr(piece, "role", "") in {"field_gate", "pen_gate"}):
                rows.append((y - y0) * width + x - x0)
    for road in getattr(skeleton, "roads", ()):
        for x, y in road.polyline:
            x, y = int(x), int(y)
            if x0 <= x <= x1 and y0 <= y <= y1:
                rows.append((y - y0) * width + x - x0)
                if len(rows) > 240000:
                    return None
    if len(rows) > 240000:
        return None
    return x0, y0, width, size, rows


def _offsets(values, radius):
    edge = 2 * radius + 1
    i = 0
    for distance in range(2, radius + 1):
        end = i + 4 * distance
        yield distance, [(p % edge - radius, p // edge - radius) for p in values[i:end] if p >= 0]
        i = end


@contextmanager
def extraction_batches(sim, client, verify=False, *, residents=()):
    """Keep terrain reads, live resource gates, scores and reservations in game order."""
    system = sim.professions
    rings, harvest = system._tree_rings, system._harvest_cells
    access, target = system._prepare_logging_access, system._tree_target
    gen = getattr(system.world, "generator", None)
    stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0, searches=0,
                 fields=0, chunks=0, grids=0, sparse_reads=0)
    disabled = False
    area = None
    in_access = False
    generate = getattr(gen, "generate_chunk", None)

    def failed():
        nonlocal disabled
        # Terrain and simulation messages share one untagged pipe. A late
        # reply must never be mistaken for the next actor's result.
        if hasattr(client, "pipe"):
            client.pipe.close()
        if verify:
            raise
        disabled = True
        stats["errors"] += 1

    def search(origin, radius, claimed):
        nonlocal area
        if (disabled or not 2 <= radius <= 60 or len(claimed) > 7316
                or any(type(v) is not int for xy in claimed for v in xy)):
            stats["fallback"] += 1
            return rings(origin, radius, claimed)
        edge = 2 * radius + 1
        words = 2 * radius * (radius + 1) - 4
        rows = array("i", [-1])
        for x, y in claimed:
            dx, dy = x - origin.x, y - origin.y
            if 2 <= abs(dx) + abs(dy) <= radius:
                rows.append((dy + radius) * edge + dx + radius)
        try:
            values, ns = client.simulation("ws_extraction_v1", array("i", [0, radius]), rows, words)
            if len(values) != words or min(values) < -1 or max(values) >= edge * edge:
                raise ValueError("invalid logging search area")
        except (OSError, RuntimeError, ValueError, EOFError):
            failed()
            return rings(origin, radius, claimed)
        if verify:
            if list(_offsets(values, radius)) != list(rings(origin, radius, claimed)):
                raise AssertionError(f"Logging search order differs at {origin}")
            stats["verified"] += 1
        stats["batches"] += 1
        stats["searches"] += 1
        stats["dll_ns"] += ns
        if max(abs(origin.x), abs(origin.y)) <= 10**9 - radius:
            area = origin.x - radius, origin.y - radius, edge, edge, 1
        return _offsets(values, radius)

    def field(skeleton, cells):
        packed = None if disabled else _plots(system, skeleton, cells)
        if packed is None:
            stats["fallback"] += 1
            return harvest(skeleton, cells)
        x0, y0, width, size, rows = packed
        try:
            params = array("i", [1, size, len(cells)])
            values, ns = client.simulation("ws_extraction_v1", params, rows, len(cells) + 1)
            if len(values) != len(cells) + 1 or not 0 <= values[0] <= len(cells):
                raise ValueError("invalid field size")
            result = []
            previous = -1
            for p in values[1:1 + values[0]]:
                if not previous < p < size:
                    raise ValueError("invalid field cell order")
                result.append((x0 + p % width, y0 + p // width))
                previous = p
        except (OSError, RuntimeError, ValueError, EOFError):
            failed()
            return harvest(skeleton, cells)
        if verify:
            if result != harvest(skeleton, cells):
                raise AssertionError("Harvest cells differ from the physical field")
            stats["verified"] += 1
        stats["batches"] += 1
        stats["fields"] += 1
        stats["dll_ns"] += ns
        return result

    def supported():
        return (not disabled and isinstance(gen, WorldGenerator) and gen.version == 9
                and gen.coast_morphology_version == 2 and not hasattr(gen, "sample_batch"))

    from tools.blood_terrain.forestry import LoggingTerrain
    forecast = LoggingTerrain()
    if residents and supported():
        try:
            forecast.prepare(sim, residents, client)
        except (OSError, RuntimeError, ValueError, EOFError):
            failed()
    stats.update(primed_chunks=len(forecast.chunks), primed_cells=len(forecast.terrain),
                 reused_chunks=0, reused_cells=0)

    def find(npc, town, minute):
        nonlocal area
        if not supported():
            return target(npc, town, minute)
        from tools.blood_terrain.preview import _terrain
        area = None
        terrain = gen.terrain_at
        land, climate = gen.landforms_v8.sample, gen.climate_v8.sample
        warmed = forecast.terrain if forecast.terrain and forecast.valid(gen) else {}

        def read(pos):
            # Only the game's own sparse reader can trigger this, after its
            # pinned, stored and delta checks. No terrain chunks are produced.
            if pos in warmed:
                stats["reused_cells"] += 1
                stats["sparse_reads"] += 1
                if verify and terrain(pos) != warmed[pos]:
                    raise AssertionError(f"Prepared logging terrain differs at {pos}")
                return warmed[pos]
            if not disabled and area is not None and gen.grid is None:
                try:
                    gen.prepare(*area)
                except (OSError, RuntimeError, ValueError, EOFError):
                    failed()
                else:
                    stats["grids"] += 1
                    stats["dll_ns"] += gen.grid.dll_ns
            if gen.grid is not None and gen.grid.contains(pos.x, pos.y):
                stats["sparse_reads"] += 1
                if verify:
                    xy = pos.x, pos.y
                    if gen.grid.land(*xy) != land(*xy) or gen.grid.climate(*xy) != climate(*xy):
                        raise AssertionError(f"Logging field mismatch at {pos}")
            return terrain(pos)

        observer = gen.generate_chunk
        with (_terrain(gen, client), forecast.placements(sim, verify), patch.object(gen, "generate_chunk", observer),
              patch.object(gen, "terrain_at", read)):
            return target(npc, town, minute)

    def prepare(*points):
        nonlocal in_access
        previous = in_access
        in_access = True
        try:
            return access(*points)
        finally:
            in_access = previous

    def chunk(key):
        if not in_access or key.z or not supported():
            return generate(key)
        if key in forecast.chunks and forecast.valid(gen):
            result = forecast.chunks.pop(key)
            if verify and result != generate(key):
                raise AssertionError(f"Prepared logging access differs at {key}")
            stats["reused_chunks"] += 1
            stats["chunks"] += 1
            return result
        from tools.blood_terrain.preview import _terrain
        # Install below observers. Both the native fallback and the optional
        # reference comparison call the saved generator, never the observer.
        try:
            with patch.object(gen, "generate_chunk", generate), _terrain(gen, client):
                result = gen.generate_chunk(key)
        except (OSError, RuntimeError, ValueError, EOFError):
            failed()
            return generate(key)
        if verify and result != generate(key):
            raise AssertionError(f"Logging access chunk mismatch at {key}")
        stats["chunks"] += 1
        return result

    projection = patch.object(gen, "generate_chunk", chunk) if supported() else nullcontext()
    with (projection, patch.object(system, "_tree_rings", search),
          patch.object(system, "_harvest_cells", field),
          patch.object(system, "_prepare_logging_access", prepare),
          patch.object(system, "_tree_target", find)):
        yield stats
