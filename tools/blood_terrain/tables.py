"""Seed-dependent inputs for one bounded WORLDGEN v8/v9 sampling request."""
from __future__ import annotations

from array import array

from worldseed.world.climate_v8 import CLIMATE_NODE
from worldseed.world.landforms import (
    BASIN_CELL, MAJOR_RANGE_CELL, TECTONIC_CELL, VALLEY_CELL, _DIRECTIONS,
)


# Layer numbers are part of the ws_terrain ABI. The tuple order is namespace,
# period and the world-coordinate offsets applied before lattice division.
_NOISE = {
    0: ("v8:continental:macro", 4096, 0, 0),
    1: ("v8:continental:meso", 1536, 8113, -2909),
    2: ("v8:uplift", 2048, -19001, 7001),
    3: ("v8:plateau", 1792, 44021, 17011),
    4: ("v8:rough:meso", 256, -701, 503),
    5: ("v8:rough:local", 72, 97, -193),
    6: ("v8:coast-detail", 512, 2309, -811),
    11: ("v8:climate:humidity", 2304, 17011, -9017),
    12: ("v8:climate:temperature", 2048, -41003, 9237),
}


def _basins(land, cx, cy):
    # LandformSampler._basin and _structural_valley construct these features
    # inline. Pack their geometry once per cell, leaving seed draws in Python.
    feature = land._feature_hash
    for gy in range(cy - 1, cy + 2):
        for gx in range(cx - 1, cx + 2):
            if feature("v8:basin-active", gx, gy) % 100 >= 28:
                continue
            bx = gx * BASIN_CELL + feature("v8:basin-x", gx, gy) % BASIN_CELL
            by = gy * BASIN_CELL + feature("v8:basin-y", gx, gy) % BASIN_CELL
            radius = 440 + feature("v8:basin-radius", gx, gy) % 820
            amplitude = 30000 + feature("v8:basin-amp", gx, gy) % 35536
            yield bx, by, bx, by, radius, amplitude


def _valleys(land, cx, cy):
    feature = land._feature_hash
    cell = VALLEY_CELL
    for gy in range(cy - 1, cy + 2):
        for gx in range(cx - 1, cx + 2):
            if feature("v8:valley-active", gx, gy) % 100 >= 24:
                continue
            mx = gx * cell + cell // 4 + feature("v8:valley-x", gx, gy) % (cell // 2)
            my = gy * cell + cell // 4 + feature("v8:valley-y", gx, gy) % (cell // 2)
            direction = land._stress_direction(mx, my) + feature("v8:valley-turn", gx, gy) % 3 - 1
            dx, dy = _DIRECTIONS[direction % len(_DIRECTIONS)]
            length = 900 + feature("v8:valley-len", gx, gy) % 900
            dx, dy = dx * length // 1024, dy * length // 1024
            width = 180 + feature("v8:valley-width", gx, gy) % 320
            amplitude = 36000 + feature("v8:valley-amp", gx, gy) % 29536
            yield mx - dx, my - dy, mx + dx, my + dy, width, amplitude


def build_tables(generator, x: int, y: int, width: int, height: int, step: int) -> array:
    """Return 14 header rows and their payloads. All offsets count signed i64 words."""
    land, climate = generator.landforms_v8, generator.climate_v8
    data = array("q", [0]) * (14 * 8)
    if data.itemsize != 8:
        raise RuntimeError("terrain tables require 64-bit signed words")

    # Include the far interpolation corners and both upwind land probes.
    nx0, ny0 = x // CLIMATE_NODE, y // CLIMATE_NODE
    nx1 = (x + (width - 1) * step) // CLIMATE_NODE + 1
    ny1 = (y + (height - 1) * step) // CLIMATE_NODE + 1
    x0, y0 = nx0 * CLIMATE_NODE - 576, ny0 * CLIMATE_NODE - 576
    x1, y1 = nx1 * CLIMATE_NODE + 576, ny1 * CLIMATE_NODE + 576

    def header(layer, xs, ys, period, ox=0, oy=0):
        data[8 * layer:8 * layer + 8] = array("q", (
            xs.start, ys.start, len(xs), len(ys), period, ox, oy, len(data),
        ))

    for layer, (name, period, ox, oy) in _NOISE.items():
        xs = range((x0 + ox) // period, (x1 + ox) // period + 2)
        ys = range((y0 + oy) // period, (y1 + oy) // period + 2)
        header(layer, xs, ys, period, ox, oy)
        data.extend(land._lattice_value(name, ix, iy) for iy in ys for ix in xs)

    for layer, period, segments in (
        (7, MAJOR_RANGE_CELL, land._major_segments),
        (8, TECTONIC_CELL, land._branch_segments),
        (9, BASIN_CELL, lambda cx, cy: _basins(land, cx, cy)),
        (10, VALLEY_CELL, lambda cx, cy: _valleys(land, cx, cy)),
    ):
        xs = range(x0 // period, x1 // period + 1)
        ys = range(y0 // period, y1 // period + 1)
        header(layer, xs, ys, period)
        index = len(data)
        data.extend(array("q", [0]) * (2 * len(xs) * len(ys)))
        for iy in ys:
            for ix in xs:
                data[index] = len(data)
                for segment in segments(ix, iy):
                    data.extend(segment)
                data[index + 1] = (len(data) - data[index]) // 6
                index += 2

    xs, ys = range(nx0, nx1 + 1), range(ny0, ny1 + 1)
    header(13, xs, ys, CLIMATE_NODE)
    for iy in ys:
        wy = iy * CLIMATE_NODE
        heat = climate._latitude_heat(wy)
        for ix in xs:
            data.extend(climate._wind_vector(ix * CLIMATE_NODE, wy, heat))
    return data
