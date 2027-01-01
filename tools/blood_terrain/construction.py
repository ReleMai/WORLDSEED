"""Temporary geometry batches for the current settlement construction rules."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from functools import lru_cache
from time import perf_counter_ns
from unittest.mock import patch

from worldseed.systems.settlement_planner import _bounds, _ConstructionLayout


class _Obstacles:
    """Test one cell without copying every reserved plot for every doorway."""

    __slots__ = ("footprint", "reserved", "parcel")

    def __init__(self, footprint, reserved, parcel):
        self.footprint = footprint
        self.reserved = reserved
        self.parcel = parcel

    def __contains__(self, point):
        return point in self.footprint or (point in self.reserved and point not in self.parcel)


def _unpack(left, top, width, cells, values):
    shapes = (None, "straight", "corner", "reinforced")
    walls, footprint, interior, fixtures = [], [], [], []
    clearance, outside, enclosed = set(), set(), set()
    groups = {}

    def position(i):
        return left + i % width, top + i // width

    for i, bits in enumerate(cells):
        p = position(i)
        code = values[i + 2]
        if bits:
            footprint.append(p)
        if code & 3:
            walls.append((p, shapes[code & 3]))
        if bits & 4:
            interior.append(p)
        if code & 4:
            clearance.add(p)
        if code & 8:
            outside.add(p)
        if code >= 16:
            enclosed.add(p)
            groups.setdefault(code >> 4, set()).add(p)
    for side, i in zip(("primary", "secondary"), values[:2]):
        if i != -1:
            fixtures.append((side, position(i)))
    # Python starts each room at the lowest (x, y) still unassigned.
    rooms = outside, enclosed, sorted(groups.values(), key=min)
    return _ConstructionLayout(walls, footprint, interior, clearance, fixtures, rooms)


@contextmanager
def construction_batches(planner, client, verify=False):
    """Python owns piece definitions, tags, stable IDs and all plan writes."""
    stats = dict(batches=0, cells=0, walls=0, rooms=0, fixtures=0, fallback=0,
                 verified=0, batch_ns=0, dll_ns=0)
    original = planner._construction_layout
    original_obstacles = planner._access_obstacles

    def obstacles(footprint, parcel):
        result = _Obstacles(footprint, planner._access_reserved, parcel)
        if verify:
            expected = original_obstacles(footprint, parcel)
            for cell in footprint | parcel | planner._access_reserved:
                if (cell in expected) != (cell in result):
                    raise AssertionError(f"Different reserved cell at {cell}")
        return result

    def layout(walls, doors, interior, exterior, landings, entrance, split):
        start = perf_counter_ns()
        args = walls, doors, interior, exterior, landings, entrance, split
        left, top, right, bottom = _bounds(walls | doors | interior)
        width, height = right - left + 1, bottom - top + 1
        if (planner.version not in (17, 18, 19, 20, 21, 22, 23, 24, 25) or max(width, height) > 32 or entrance not in landings
                or not landings <= interior or not exterior <= doors
                or (split is not None and not left < split < right)):
            stats["fallback"] += 1
            return original(*args)

        def index(point):
            return (point[1] - top) * width + point[0] - left

        cells = array("i", [0]) * (width * height)
        for group, bit in ((walls, 1), (doors, 2), (interior, 4), (landings, 8), (exterior, 16)):
            for p in group:
                cells[index(p)] |= bit
        column = -1 if split is None else split - left
        values, elapsed = client.construction(width, height, index(entrance), column, cells)
        result = _unpack(left, top, width, cells, values)
        stats["batch_ns"] += perf_counter_ns() - start
        stats["dll_ns"] += elapsed
        stats["batches"] += 1
        stats["cells"] += len(result.footprint)
        stats["walls"] += len(result.walls)
        stats["rooms"] += len(result.rooms[2])
        stats["fixtures"] += len(result.fixtures)
        if verify:
            expected = original(*args)
            if result != expected:
                raise AssertionError(f"Construction geometry differs at {entrance}: {result} != {expected}")
            stats["verified"] += 1
        return result

    with ExitStack() as scope:
        scope.enter_context(patch.object(planner, "_construction_layout", layout))
        if planner.version in (17, 18, 19, 20, 21, 22, 23, 24, 25):
            scope.enter_context(patch.object(planner, "_access_obstacles", obstacles))
            # A single planner uses one fixed content registry throughout generation.
            for name in ("_wall_piece_for", "_material_choices", "_fixture_piece"):
                cached = lru_cache(maxsize=128)(getattr(planner, name))
                scope.enter_context(patch.object(planner, name, cached))
        yield stats
