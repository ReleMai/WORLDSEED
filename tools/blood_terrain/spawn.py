"""Benchmark the radius-14 audits inside the wilderness spawn search."""
from __future__ import annotations

from array import array
from collections import deque
from itertools import islice
from time import perf_counter_ns

from worldseed.app import _find_spawn as _original
from worldseed.core.coords import WorldPos
from worldseed.world.start_sites import land_sites


OPEN, WATER, STONE, BRANCH, FIBER, EDIBLE, TREE = 1, 2, 4, 8, 16, 32, 64
PRIMITIVES = STONE | BRANCH | FIBER
BONUS = {"core:grass", "core:forest"}
PREFERRED = BONUS | {"core:sand", "core:scrub", "core:tundra", "core:berry_thicket"}
NEIGHBORS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _refine(world, resources, offsets, cx, cy):
    gen = world.generator
    terrains = world.registry.terrains
    fallback = None
    for _, dx, dy in offsets:
        p = WorldPos(cx + dx, cy + dy)
        tid = gen.terrain_at(p)
        if tid not in PREFERRED or tid not in terrains or not terrains[tid].passable:
            continue
        neighbors = (terrains.get(gen.terrain_at(WorldPos(p.x + x, p.y + y))) for x, y in NEIGHBORS)
        if sum(bool(t and t.passable) for t in neighbors) < 3 or resources.blocks_movement(p):
            continue
        fallback = fallback or p
        fields = gen.sample_fields(p)
        for f in world.registry.resources.values():
            if ("tree" in f.tags and (not f.terrains or tid in f.terrains)
                    and f.min_temp <= fields.temperature <= f.max_temp
                    and f.min_moisture <= fields.moisture <= f.max_moisture):
                return p
    return fallback


def _mature(resources, p):
    view = resources.feature_at(p)
    if view and view.stage == "mature":
        return resources.registry.resources.get(view.feature_id)


def _far_tree(resources, p):
    for y in range(p.y - 28, p.y + 29, 2):
        for x in range(p.x - 28, p.x + 29, 2):
            feature = _mature(resources, WorldPos(x, y))
            if feature and "tree" in feature.tags:
                return True
    return False


def _cells(world, resources, p):
    cells = array("i", (p.x, p.y, 0))
    items = resources.registry.items
    for y in range(p.y - 14, p.y + 15):
        for x in range(p.x - 14, p.x + 15):
            q = WorldPos(x, y)
            tile = world.tile_at(q)
            if q == p:
                cells[2] = int(tile.terrain_id in BONUS)
            bits = WATER if "water" in tile.terrain.tags else 0
            f = _mature(resources, q)
            # Collision checks use the same mature feature. The collision-only
            # shoreline shortcut can skip just the nonblocking reeds.
            if tile.terrain.passable and not (f and f.blocks_movement):
                bits |= OPEN
            if f:
                if "tree" in f.tags:
                    bits |= TREE
                if not f.required_tool_tag:
                    if "core:stone" in f.yields:
                        bits |= STONE
                    if "core:stout_branch" in f.yields:
                        bits |= BRANCH
                    if "core:brush" in f.yields:
                        bits |= FIBER
                    if any(items.get(i) and items[i].nutrition > 0 for i in f.yields):
                        bits |= EDIBLE
            cells.append(bits)
    return cells


def _reference(world, resources, p):
    """Check opportunities and reach without consulting the packed input."""
    water = tree = False
    yields = set()
    for y in range(p.y - 14, p.y + 15):
        for x in range(p.x - 14, p.x + 15):
            q = WorldPos(x, y)
            water |= "water" in world.tile_at(q).terrain.tags
            view = resources.feature_at(q)
            if view and view.stage == "mature":
                definition = resources.registry.resources.get(view.feature_id)
                if definition:
                    tree |= "tree" in definition.tags
                    if not definition.required_tool_tag:
                        yields.update(definition.yields)
    items = resources.registry.items
    edible = any(i in items and items[i].nutrition > 0 for i in yields)
    flags = WATER * water + TREE * tree + EDIBLE * edible
    flags += STONE * ("core:stone" in yields) + BRANCH * ("core:stout_branch" in yields)
    flags += FIBER * ("core:brush" in yields)
    seen = set()
    queue = deque()
    if world.is_passable(p) and not resources.blocks_movement(p):
        seen.add(p)
        queue.append(p)
    while queue:
        cur = queue.popleft()
        for dx, dy in NEIGHBORS:
            q = WorldPos(cur.x + dx, cur.y + dy)
            if q in seen or max(abs(q.x - p.x), abs(q.y - p.y)) > 14:
                continue
            if world.is_passable(q) and not resources.blocks_movement(q):
                seen.add(q)
                queue.append(q)
    score = len(seen) + (90 if world.tile_at(p).terrain_id in BONUS else 0)
    score += (45 if flags & WATER else 0) + (30 if flags & EDIBLE else 0)
    return flags, len(seen), score - (abs(p.x) + abs(p.y)) // 8


def find_spawn(world, origin, resources, stats, verify=False):
    """Retain Python's shortlist, timber extension, tie order and five-site stop."""
    stats.update(candidates=0, viable=0, reachable=[], scores=[], flags=[], positions=[],
                 dll_ns=0, worker_ns=0)
    gen = world.generator
    if (origin != "wilderness" or resources is None or gen.version not in (8, 9)
            or not hasattr(gen, "sample_batch")):
        return _original(world, origin, resources)
    offsets = sorted((abs(x) + abs(y), x, y)
                     for y in range(-96, 97, 8) for x in range(-96, 97, 8))
    fallback = best = None
    best_score = -10**9
    for _, _, cx, cy in islice(land_sites(gen), 160):
        p = _refine(world, resources, offsets, cx, cy)
        if p is None:
            continue
        fallback = fallback or p
        cells = _cells(world, resources, p)
        start = perf_counter_ns()
        result, elapsed = gen.sample_batch.spawn(cells)
        stats["worker_ns"] += perf_counter_ns() - start
        stats["dll_ns"] += elapsed
        flags, reach, score = result
        if verify:
            expected = _reference(world, resources, p)
            if (flags, reach, score) != expected:
                raise AssertionError(f"Spawn audit mismatch at {p}: {result} != {expected}")
        stats["candidates"] += 1
        stats["positions"].append((p.x, p.y))
        stats["reachable"].append(reach)
        stats["scores"].append(score)
        stats["flags"].append(flags)
        # Keep the original farther scan even when another viability gate fails.
        tree = flags & TREE or _far_tree(resources, p)
        if flags & PRIMITIVES != PRIMITIVES or not tree or reach < 450:
            continue
        if score > best_score:
            best, best_score = p, score
        stats["viable"] += 1
        if stats["viable"] == 5:
            break
    return best or fallback or WorldPos(0, 0)
