"""Tools-only resourcegen v5 placement. Keep seeded draws and neighbor reads in Python."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
from time import perf_counter_ns
from unittest.mock import patch

from tools.blood_terrain.living import chunk_batches
from tools.blood_terrain.worker import MAX_WORDS, SparseGrid
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey
from worldseed.core.rng import hash_u64
from worldseed.systems.resources import ResourceSystem
from worldseed.world.generator import WorldFields


def _seasonal(system, season):
    """Index the registry's sorted habitat rows once per preparation pass."""
    definitions = array("i", [0] * 4)  # empty terrain
    index = {}
    for tid, entries in system.by_terrain.items():
        rows = tuple(f for f in entries if not f.seasons or season in f.seasons)
        if len(rows) > 63 or len(definitions) + 4 + 5 * len(rows) > MAX_WORDS:
            return None  # expanded definitions still work through ordinary Python
        index[tid] = len(definitions), rows
        definitions.extend((system._structural_budget(tid, None), system._ground_budget(tid, None),
                            int(tid in {"core:forest", "core:grass", "core:berry_thicket"}),
                            int(tid in {"core:forest", "core:grass", "core:scrub"})))
        for f in rows:
            try:
                definitions.extend((int(system._is_structural(f)), f.min_temp, f.max_temp,
                                    f.min_moisture, f.max_moisture))
            except OverflowError:
                return None  # modded habitat bounds outside the signed 32-bit ABI
    return definitions, index


def _pick(system, rows, mask, x, y, kind):
    # The rarity draw depends only on this species and cell. Postponing it
    # until the budget and climate tests pass cannot change a later draw.
    if not 0 <= mask < 1 << len(rows):
        raise RuntimeError("Blood returned an invalid resource mask")
    eligible = []
    while mask:
        bit = mask & -mask
        mask -= bit
        f = rows[bit.bit_length() - 1]
        if "salvage_expansion" in f.tags:
            rarity = 5 if "rare_flora" in f.tags else 28 if "uncommon_flora" in f.tags else 120
            if hash_u64(system.seed, "salvage-flora-rarity", system.version, f.id, x, y) % 1000 >= rarity:
                continue
        eligible.append(f)
    return system._weighted_pick(eligible, x, y, kind)


def _python_masks(system, keys, index, cells):
    """Independent control for the filter alone on the same prepared rolls."""
    masks = array("q", [0]) * (2 * len(keys))
    for i, (_, _, tid, _) in enumerate(keys):
        _, rows = index.get(tid, (0, ()))
        if not rows:
            continue
        moisture, temp, fertility, stand, ground, patch_roll = cells[i * 8 + 2:i * 8 + 8]
        fields = WorldFields(0, moisture, temp, fertility)
        bonus = 115 if patch_roll < 220 else 30 if patch_roll < 470 else -60
        trees = stand < system._structural_budget(tid, fields)
        forage = ground < max(12, min(330, system._ground_budget(tid, fields) + bonus))
        if trees or forage:
            for j, f in enumerate(rows):
                if f.min_temp <= temp <= f.max_temp and f.min_moisture <= moisture <= f.max_moisture:
                    if system._is_structural(f):
                        if trees:
                            masks[2 * i] |= 1 << j
                    elif forage:
                        masks[2 * i + 1] |= 1 << j
    return masks


def _build(system, cx, cy, season, table, stats, verify):
    start = perf_counter_ns()
    definitions, index = table
    gen = system.world.generator
    terrain = system.world.cache.get(ChunkKey(cx, cy)).terrain
    cells = array("i")
    patches = {}
    keys = []
    for i, tile in enumerate(terrain):
        x, y = cx * 32 + i % 32, cy * 32 + i // 32
        tid = system.registry.terrain_id(tile)
        offset, rows = index.get(tid, (0, ()))
        keys.append((x, y, tid, season))
        if not rows:
            cells.extend((0,) * 8)
            continue
        fields = gen.grid.fields(x, y)
        key = x // 6, y // 6
        if key not in patches:
            patches[key] = hash_u64(system.seed, "resource3-ground-patch", system.version, *key) % 1000
        ground = hash_u64(system.seed, "resource3-ground-gate", system.version, x, y) % 1000
        cells.extend((offset, len(rows), fields.moisture, fields.temperature, fields.fertility,
                      system._structural_gate(x, y), ground, patches[key]))
    sent = perf_counter_ns()
    masks, dll_ns = gen.sample_batch.resources(cells, definitions)
    received = perf_counter_ns()
    stats["cells"] += len(keys)
    stats["batch_ns"] += received - start
    stats["worker_ns"] += received - sent
    stats["dll_ns"] += dll_ns
    if verify:
        check = perf_counter_ns()
        expected = _python_masks(system, keys, index, cells)
        stats["python_masks_ns"] += perf_counter_ns() - check
        if masks != memoryview(expected):
            raise AssertionError(f"Resource filter mismatch in chunk {(cx, cy)}")

    # Cache the unthinned candidates first. The game's normal spacing rule
    # can then ask for adjacent candidates, including across a chunk seam.
    candidates = system._structural_cache
    for i, key in enumerate(keys):
        if key not in candidates:
            x, y, tid, _ = key
            mask = masks[2 * i]
            candidates[key] = _pick(system, index[tid][1], mask, x, y, "struct") if mask else None
    result = []
    for i, key in enumerate(keys):
        if key in system._raw_cache:
            result.append(system._raw_cache[key])
            continue
        x, y, tid, _ = key
        feature = candidates[key]
        if feature is None or not system._structural_spaced(x, y, tid, season, feature):
            mask = masks[2 * i + 1]
            feature = _pick(system, index[tid][1], mask, x, y, "ground") if mask else None
        result.append(feature.id if feature else None)
    return tuple(result)


@contextmanager
def resource_batches(system, verify=False):
    """Only replace the builder. Python controls cache hits, order, storage and depletion."""
    stats = dict(cells=0, batch_ns=0, worker_ns=0, dll_ns=0, chunks=0)
    gen = system.world.generator
    if system.version != 5 or gen.version not in (8, 9) or CHUNK_SIZE != 32:
        yield stats
        return
    original = system._build_feature_chunk
    tables = {}
    if verify:
        stats["python_masks_ns"] = 0
        reference = ResourceSystem(system.state, system.registry, system.seed, system.world, version=system.version)

    def build(cx, cy, season):
        x, y = cx * 32, cy * 32
        grid = gen.grid
        if (grid is None or isinstance(grid, SparseGrid) or grid.step != 1 or not grid.contains(x, y)
                or not grid.contains(x + 31, y + 31)):
            return original(cx, cy, season)
        # Leave room for the chunk and its four cardinal borders. A Python
        # neighbor lookup can otherwise flush the candidate cache mid-pass.
        if len(system._structural_cache) + 32 * 32 + 4 * 32 > 131072:
            return original(cx, cy, season)
        if season not in tables:
            tables[season] = _seasonal(system, season)
        if tables[season] is None:
            return original(cx, cy, season)
        result = _build(system, cx, cy, season, tables[season], stats, verify)
        if verify:
            expected = reference._build_feature_chunk(cx, cy, season)
            if result != expected:
                i = next(i for i, pair in enumerate(zip(result, expected)) if pair[0] != pair[1])
                raise AssertionError(f"Resource mismatch at {(x + i % 32, y + i // 32)}: {result[i]} != {expected[i]}")
        return result

    with patch.object(system, "_build_feature_chunk", build), chunk_batches(gen, stats, verify):
        yield stats
