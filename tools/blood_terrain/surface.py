"""Benchmark-only v9 chunk materialization, before and after drainage preparation."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from time import perf_counter_ns
from unittest.mock import patch

from tools.blood_terrain.living import _drainage
from tools.blood_terrain.worker import STRIDE, SparseGrid
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import WorldPos, chunk_origin
from worldseed.world.chunk import Chunk


COVER = ("", "grass", "forest", "rock", "tundra", "scrub", "ocean_wade", "ocean_shallow",
         "ocean_shelf", "ocean_deep", "wetland", "floodplain", "lake_shallow", "lake_deep")
DETAILED_COVER = COVER + ("riverbank",)
LAYERS = (
    ("v9:landcover:warp-x", 256, 0, 0, 0),
    ("v9:landcover:warp-y", 256, 0, 0, 0),
    ("v9:landcover:groves", 80, 0, 0, 32),
    ("v9:landcover:clearings", 32, 0, 0, 32),
    ("hydrology-lake-edge-v1", 48, 19031, -7717, 0),
)


def _tables(gen, x, y):
    # Keep Python as the authority for seeded noise, topography and coast geometry.
    data = array("q", [0]) * 40
    data.extend((x, y))
    for j in range(3):
        for i in range(3):
            data.extend(gen.surface_v9._topographic_node(x // 16 + i, y // 16 + j))
    for j in range(4):
        for i in range(4):
            coarse = gen.coast_v8.sample(WorldPos(x + 8 * i, y + 8 * j), prepared_only=True)
            d = coarse.coast_distance
            data.append(-1 - d if coarse.ocean else d)
    for layer, (name, period, ox, oy, pad) in enumerate(LAYERS):
        xs = range((x - pad + ox) // period, (x + 31 + pad + ox) // period + 2)
        ys = range((y - pad + oy) // period, (y + 31 + pad + oy) // period + 2)
        header = (xs.start, ys.start, len(xs), len(ys), period, ox, oy, len(data))
        data[8 * layer:8 * layer + 8] = array("q", header)
        data.extend(gen._lattice_value(name, ix, iy) for iy in ys for ix in xs)
    return data


def _fields(gen, x, y):
    grid = gen.grid
    if (grid is None or isinstance(grid, SparseGrid) or grid.step != 1
            or not grid.contains(x, y) or not grid.contains(x + 31, y + 31)):
        gen.prepare(x - 2, y - 2, 36, 36, 1)
        grid = gen.grid
    terrain = array("i")
    for row in range(y, y + 32):
        offset = grid._index(x, row)
        terrain.frombytes(grid.values[offset:offset + 32 * STRIDE].cast("B"))
    return terrain


def _project(gen, key, x, y, water, mouths, stats, detailed):
    fields = _fields(gen, x, y)
    args = _tables(gen, x, y), fields, array("i", water)
    submit = gen.sample_batch.surface
    codes, elapsed = submit(*args, detailed=True) if detailed else submit(*args)
    index = gen.registry.terrain_index
    cover = DETAILED_COVER if detailed else COVER
    ids = [None] + [index("core:" + name) for name in cover[1:]]
    cave = index("core:cave_mouth")
    chunk = Chunk.empty(key)
    fallback = 0
    for i, code in enumerate(codes):
        px, py = x + i % 32, y + i // 32
        ocean = 6 <= code <= 9
        # All low coastal land is already deferred. Coastal mouths can also
        # change ocean cells, and cave entrances take precedence over drainage.
        if not code or (ocean and mouths):
            fallback += 1
            value = index(gen.terrain_at(WorldPos(px, py)))
        elif not ocean and gen._connector_span(px, py) > 0:
            value = cave
        else:
            value = ids[code]
        chunk.terrain[i] = value
    gen.sites.overlay(key, chunk, gen.registry)
    stats["native"] += 1024 - fallback
    stats["fallback"] += fallback
    stats["dll_ns"] += elapsed
    return chunk


@contextmanager
def surface_batches(gen, verify=False, *, detailed=False):
    generate = gen.generate_chunk
    stats = dict(chunks=0, drained_chunks=0, native=0, fallback=0, dll_ns=0, batch_ns=0)

    def chunk(key):
        if key.z or CHUNK_SIZE != 32 or gen.version != 9 or gen.coast_morphology_version != 2:
            return generate(key)
        start = perf_counter_ns()
        origin = chunk_origin(key)
        x, y = origin.x, origin.y
        hydro = gen.hydrology
        water = [0]
        mouths = False
        if hydro is not None:
            domain = hydro.cached_domain(*hydro.domain_for_world(x, y))
            if (domain is None or domain.version != 2 or hydro.morphology_version != 2
                    or domain.lattice_spacing != 16 or len(domain.channel_gradient) != domain.width * domain.height):
                return generate(key)
            water = _drainage(hydro, domain, x, y, sites=2 if detailed else False)
            if water is None:
                return generate(key)
            _, buckets = gen.coastal_mouths.plans(domain)
            mouths = (key.x, key.y) in buckets
            stats["drained_chunks"] += 1
        old = gen.grid
        try:
            result = _project(gen, key, x, y, water, mouths, stats, detailed)
        finally:
            gen.grid = old
        stats["chunks"] += 1
        stats["batch_ns"] += perf_counter_ns() - start
        if verify:
            expected = generate(key)
            if result != expected:
                i = next(i for i, v in enumerate(result.terrain) if v != expected.terrain[i])
                raise AssertionError(f"Surface mismatch at {x + i % 32},{y + i // 32}: "
                                     f"{result.terrain[i]} != {expected.terrain[i]}")
        return result

    with patch.object(gen, "generate_chunk", chunk):
        yield stats
