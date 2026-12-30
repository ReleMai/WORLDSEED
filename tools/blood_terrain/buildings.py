"""Batch geometric queries while the planner retains all placement decisions."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from operator import itemgetter
from time import perf_counter_ns
from unittest.mock import patch


@contextmanager
def building_batches(planner, client, verify=False, *, facades=True):
    """Use one plot's approach rankings and one append-only road index at a time."""
    stats = dict(worksites=0, targets=0, facades=0, paths=0, road_reads=0, fallback=0,
                 verified_sites=0, verified_targets=0, verified_paths=0, dll_ns=0, batch_ns=0)
    reference_geometry = planner._worksite_geometry
    reference_targets = planner._service_targets
    reference_paths = planner._facade_frontages
    reference_roads = planner._road_cell_set
    generate = planner._generate_buildings
    ranked = {}
    ranked_roads = None

    def geometry(cells, road_cells):
        nonlocal ranked_roads
        ranked_roads = None
        ranked.clear()
        then = perf_counter_ns()
        if not 1 <= len(cells) <= 4096 or len(road_cells) > 16384:
            stats["fallback"] += 1
            return reference_geometry(cells, road_cells)
        # Translate both sets by the same offset. Absolute world coordinates
        # need not fit into i32. Input order also supplies the (y, x) tie break.
        points = sorted(cells, key=itemgetter(1, 0))
        streets = sorted(road_cells, key=itemgetter(1, 0))
        xs, ys = zip(*points, *streets)
        left, top = min(xs), min(ys)
        if max(xs) - left > 32767 or max(ys) - top > 32767:
            stats["fallback"] += 1
            return reference_geometry(cells, road_cells)

        def packed(rows):
            return array("i", (v for x, y in rows for v in (x - left, y - top)))

        indices, ns = client.worksite(packed(points), packed(streets))
        center, far, gate = (points[i] for i in indices[:3])
        for i, point in enumerate(points):
            offsets = indices[3 + 12 * i:15 + 12 * i]
            if offsets[0] != -2:
                ranked[point] = [streets[j] for j in offsets if j >= 0]
        if gate not in ranked:
            raise ValueError("worksite gate outside the parcel boundary")
        result = set(ranked), center, gate, far
        ranked_roads = road_cells
        stats["worksites"] += 1
        stats["dll_ns"] += ns
        stats["batch_ns"] += perf_counter_ns() - then
        if verify:
            if result != reference_geometry(cells, road_cells):
                raise AssertionError("worksite boundary, center, gate or fixture differs")
            stats["verified_sites"] += 1
            for point, rows in ranked.items():
                if rows != reference_targets(point, road_cells, 48):
                    raise AssertionError(f"road ranking differs at {point}")
                stats["verified_targets"] += 1
        return result

    def targets(start, road_cells, limit):
        if limit == 48 and road_cells is ranked_roads and start in ranked:
            stats["targets"] += 1
            return ranked[start]
        return reference_targets(start, road_cells, limit)

    def paths(starts, road_cells, parcel_cells, footprint):
        starts = list(starts)
        if not starts:
            return []
        then = perf_counter_ns()
        # A search can only leave the parcel/start to enter a road, at which
        # point it ends. One extra cell on each side includes every such road.
        xs, ys = zip(*parcel_cells, *starts)
        left, top = min(xs) - 1, min(ys) - 1
        width, height = max(xs) - left + 2, max(ys) - top + 2
        if max(width, height, len(starts)) > 128:
            stats["fallback"] += 1
            return reference_paths(starts, road_cells, parcel_cells, footprint)
        allowed = parcel_cells - footprint
        grid = bytearray(2 if (x, y) in road_cells else int((x, y) in allowed)
                         for y in range(top, top + height)
                         for x in range(left, left + width))
        offsets = array("i", ((y - top) * width + x - left for x, y in starts))
        try:
            rows, ns = client.frontages(width, height, grid, offsets)
        except ValueError as exc:
            # The planner treats ValueError as an unsuitable lot. A bad
            # native response must abort creation instead of losing a house.
            raise RuntimeError("invalid Blood frontage batch") from exc
        result = [(start, [(left + i % width, top + i // width) for i in row])
                  for start, row in zip(starts, rows, strict=True)]
        stats["facades"] += 1
        stats["paths"] += len(starts)
        stats["dll_ns"] += ns
        stats["batch_ns"] += perf_counter_ns() - then
        if verify:
            if result != list(reference_paths(starts, road_cells, parcel_cells, footprint)):
                raise AssertionError(f"frontage differs for {starts}")
            stats["verified_paths"] += len(starts)
        return result

    def generate_indexed(plan, roads, *args, **kwargs):
        # This list only grows by appending service paths during generation.
        # A building may update its own working set before the next request.
        seen = 0
        index = set()

        def road_set(rows):
            nonlocal seen
            if rows is not roads or len(rows) < seen:
                return reference_roads(rows)
            index.update(reference_roads(rows[seen:]))
            seen = len(rows)
            stats["road_reads"] += 1
            if verify and index != reference_roads(rows):
                raise AssertionError("incremental street index differs")
            return index.copy()

        with patch.object(planner, "_road_cell_set", road_set):
            return generate(plan, roads, *args, **kwargs)

    with ExitStack() as stack:
        stack.enter_context(patch.object(planner, "_worksite_geometry", geometry))
        stack.enter_context(patch.object(planner, "_service_targets", targets))
        if facades:
            stack.enter_context(patch.object(planner, "_facade_frontages", paths))
            stack.enter_context(patch.object(planner, "_generate_buildings", generate_indexed))
        yield stats
