"""Bounded local geometry. Neither actor permissions nor inventories are cached."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from functools import lru_cache
import sys
from unittest.mock import patch

from tools.blood_terrain.outdoor import _flags
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.systems import interior_furnishing as furnishing, walking
from worldseed.systems.ai import NPCSystem
from worldseed.systems.building import BuildingSystem
from worldseed.systems.interior_state import InteriorRect
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem
from worldseed.systems.resources import ResourceSystem, structural_ceiling
from worldseed.world.world import World

_GATES = {"entrance", "yard_gate", "field_gate", "pen_gate"}
# Low byte carries layout and resource flags. The following bytes are
# dry and wet prices, never arbitrary costs supplied by a failing library.
_WALK_WORDS = frozenset(
    mask | dry << 8 | wet << 16
    for mask in range(128) if not mask & 16 and mask & 11 in (0, 1, 2, 10)
    for dry, wet in ((0, 0), (8, 8), (10, 10), (10, 12), (14, 14), (18, 24), (28, 28))
    if not dry or (not mask & 12 and mask & 3)
)


def _plan_rows(plan, x0, y0, side=16):
    rows = array("i")
    pieces = plan.registry.settlement_pieces
    cells = plan._cells
    for y in range(y0 - 1, y0 + side + 1):
        for x in range(x0 - 1, x0 + side + 1):
            pos = x, y
            bits = 5 if plan._boards.get(pos) else 0
            if pos in plan._crossing_cells:
                bits |= 64
            cell = cells.get(pos)
            if cell:
                role = cell.structure_piece_role
                if cell.road_ids:
                    bits |= 33
                if cell.ground_piece_id or cell.structure_id or cell.occupied:
                    bits |= 1
                if cell.structure_id or role == "yard_gate":
                    bits |= 2
                if role in _GATES:
                    bits |= 16
                if cell.crossing_id or cell.fixture_piece_uid or role in ("entrance", "interior_door"):
                    bits |= 64
                if cell.structure_id in plan._shells:
                    bits |= 4
                elif cell.occupied:
                    fixture = "" if cell.fixture_piece_uid in plan._indoor_fixture_uids else cell.fixture_piece_id
                    piece = pieces.get(cell.structure_piece_id or fixture)
                    if piece:
                        if not piece.passable:
                            bits |= 4
                        elif piece.category == "decoration" or "light" in piece.tags:
                            bits |= 8
            rows.append(bits)
    return rows


def _walk(scope, sim, dispatch, stats, verify):
    system = getattr(sim, "npcs", None)
    physical = getattr(sim, "settlement_physicalization", None)
    world = getattr(sim, "world", None)
    if not (CHUNK_SIZE == 32 and type(system) is NPCSystem and type(world) is World and
            type(physical) is SettlementPhysicalizationSystem and system.world is world and
            system.settlement_physicalization is physical and type(system.building) is BuildingSystem and
            system.building.settlement_overlay is physical and type(system.property_security) is PropertySecuritySystem
            and system.property_security.physicalization is physical and type(getattr(system, "resources", None)) is ResourceSystem
            and system.resources.settlement_overlay is physical and system.resources.world is world
            and system.resources.state is sim.state and system.state is sim.state and system.building.state is sim.state
            and all(name not in vars(system.resources) for name in ("blocks_movement", "_collision_feature"))
            and "prepared_tile_at" not in vars(world) and "_walk_cost" not in vars(system)):
        return
    state = sim.state
    resources = system.resources
    catalog = resources.registry.resources
    if getattr(catalog.get("core:reed_bed"), "blocks_movement", False):
        return
    original = system._walk_cost
    ids = world.registry.terrain_ids
    terrains = [world.registry.terrain(t) for t in ids]
    registered = 0
    register = physical.register_interior

    def register_floor(floor):
        # Moving a fixture indoors only changes its own cell. Those cells
        # already require live checks, so other streets remain reusable.
        nonlocal registered
        before = physical.revision
        register(floor)
        registered += physical.revision - before

    if not 1 <= len(terrains) <= 1022 or walking.ROAD_COST != 8:
        return
    flags = [_flags(t.tags) if t.passable else 1024 for t in terrains]
    blockers = {fid: frozenset(f.terrains) for fid, f in catalog.items() if f.blocks_movement}
    predictions = getattr(system, "_walk_predictions", {})
    grids = {}
    enabled = True

    def prepare(points):
        nonlocal enabled
        # Peek only. Never promote a chunk or run a procedural resource query
        # until the real A* visits the cell in Python's normal probe order.
        season = resources._season()
        rows = array("i")
        blocks = []
        for cx, cy in points:
            ck = ChunkKey(cx, cy, 0)
            resident = world.cache.peek(ck)
            if resident is None:
                continue
            tiles = resident.terrain[:]
            placement = resources._feature_chunk_cache.get((cx, cy, season))
            rows.extend(_plan_rows(physical, cx*32, cy*32, 32))
            base = len(rows)
            rows.extend(tiles.tolist())
            if placement is not None:
                for offset, fid in enumerate(placement):
                    if fid in blockers and (not blockers[fid] or ids[tiles[offset]] in blockers[fid]):
                        rows[base + offset] |= 65536
            blocks.append((resident.key, tiles, placement))
        if not blocks:
            return
        values = dispatch([2, len(blocks), *flags], rows, len(blocks) * 1024)
        if values is None:
            enabled = False
            predictions.clear()
            return
        revision = physical.revision - registered
        # The same street can be probed by dozens of independent walks at
        # midnight. Drop every derived address on a replacement or eviction.
        prepared_cell.cache_clear()
        for block, (ck, tiles, placement) in enumerate(blocks):
            grid = values[block*1024:block*1024+1024]
            if verify:
                for i, mask in enumerate(grid):
                    p = WorldPos(ck.x*32 + i%32, ck.y*32 + i//32)
                    if (bool(mask & 1) != physical.clears_natural_feature(p)
                            or bool(mask & 4) == physical.passable(p, True)):
                        raise AssertionError(f"Physical layout differs at {p}")
            loc = ck.x, ck.y
            if len(grids) >= 24 and loc not in grids:
                oldest = next(iter(grids))
                del grids[oldest]
                predictions.pop(oldest, None)
            grids[loc] = revision, ck, tiles, placement, grid
            if sys.byteorder == "little":
                raw = memoryview(grid).cast("B")
                predictions[loc] = bytearray(raw[1::4]), bytearray(raw[2::4])
            stats["chunks"] += 1
        if verify:
            stats["verified"] += 1

    @lru_cache(maxsize=8192)
    def prepared_cell(x, y):
        # Only decode the static Blood projection here. Terrain mutations,
        # chunk residency, actor permissions and dynamic overlays stay live.
        block = grids.get((x // 32, y // 32))
        if block is None:
            return None
        revision, ck, tiles, observed, grid = block
        offset = (y & 31) * 32 + (x & 31)
        return revision, ck, tiles[offset], observed, offset, grid[offset], walking.pos_key(x, y, 0)

    @lru_cache(maxsize=8192)
    def cannot_block(x, y, tid):
        # Only the world seed, resource version and cell determine this roll.
        # Never cache occupancy, the active season, a lock or a terrain price.
        return resources._structural_gate(x, y) >= structural_ceiling(tid)

    def cost(npc, p, minute, wet=False):
        if not enabled or type(p) is not WorldPos or p.z or state.homesteads:
            return original(npc, p, minute, wet)
        x, y = p.x, p.y
        cell = prepared_cell(x, y)
        if cell is None or cell[0] != physical.revision - registered:
            prepare(((x // 32, y // 32),))
            cell = prepared_cell(x, y)
            if cell is None or cell[0] != physical.revision - registered:
                return original(npc, p, minute, wet)
        _, ck, tile, observed, offset, mask, key = cell
        if mask & 64:
            return original(npc, p, minute, wet)
        resident = world.cache.peek(ck)
        if resident is None or tile != resident.terrain[offset]:
            return original(npc, p, minute, wet)
        if key in state.structures or key in state.containers or key in state.fires or key in state.fluids:
            return original(npc, p, minute, wet)
        if mask & 2:
            if key in state.crops or key in state.soils or key in getattr(state, "channels", ()) or (mask & 8 and key in state.resource_depletion):
                return original(npc, p, minute, wet)
            season = resources._season()
            resource_key = ck.x, ck.y, season
            current = resources._feature_chunk_cache.get(resource_key)
            if current is None:
                # A newly crossed season often has no resource map yet. Only
                # a confirmed cache miss can use a guaranteed clear square.
                if (mask & 8 or resources.version < 3 or resource_key not in resources._feature_chunk_misses
                        or not cannot_block(x, y, ids[tile])):
                    return original(npc, p, minute, wet)
            elif current is not observed and (mask & 8 or current[offset] in blockers):
                return original(npc, p, minute, wet)
            # Preserve both LRU touches in their original order. In comparison
            # mode the reference call below performs them instead.
            if not verify:
                world.cache.get(ck)
                resources._load_prepared_feature_chunk(ck.x, ck.y, season)
        answer = (mask >> (16 if wet else 8)) & 255
        if verify and original(npc, p, minute, wet) != answer:
            raise AssertionError(f"Step cost differs at {p}")
        stats["steps"] += 1
        return answer

    origin = getattr(sim, "player_pos", None)
    if type(origin) is WorldPos and not origin.z:
        cx, cy = origin.x // 32, origin.y // 32
        # Two bounded packets cover the player and the most likely streets
        # around nearby outdoor walkers. New areas still prepare on demand.
        warm = {(x, y) for y in range(cy-1, cy+2) for x in range(cx-1, cx+2)}
        for actor in system.nearby_npcs(origin, 64):
            if actor.uid in state.interior_actors:
                continue
            x, y = (actor.x-16)//32, (actor.y-16)//32
            warm.update(((x, y), (x+1, y), (x, y+1), (x+1, y+1)))
        points = sorted(warm, key=lambda p: (max(abs(cx-p[0]), abs(cy-p[1])), p))[:18]
        prepare(points[:9])
        if enabled and len(points) > 9:
            prepare(points[9:])

    scope.enter_context(patch.object(system, "_walk_cost", cost))
    scope.enter_context(patch.object(physical, "register_interior", register_floor))


def _rect(r):
    return r.x, r.y, r.w, r.h


def _routes(scope, dispatch, stats, verify):
    original = furnishing._protected_routes

    @lru_cache(maxsize=128)
    def project(entry_x, entry_y, stairs, rooms, walls):
        n = len(rooms)
        params = [1, len(stairs), n, len(walls), entry_x, entry_y]
        rows = array("i", (x for rect in (*stairs, *rooms, *walls) for x in rect))
        size = 1 + 4 * (1 + len(stairs) + n * (2 * n + 1))
        result = dispatch(params, rows, size)
        if result is None:
            return None
        if not 1 <= result[0] <= (size-1)//4:
            raise ValueError("invalid protected route count")
        stats["floors"] += 1
        if verify:
            stats["verified"] += 1
        return tuple(InteriorRect(*result[i:i+4]) for i in range(1, 1 + 4*result[0], 4))

    def protect(plan):
        if not 1 <= len(plan.rooms) <= 64 or len(plan.walls) > 512 or len(getattr(plan, "stairs", ())) > 64:
            stats["fallback"] += 1
            return original(plan)
        rooms = tuple((*_rect(room.rect), int(room.uid.endswith(":gallery") or
                       any(w in room.name.lower() for w in ("gallery", "passage", "aisle", "muster"))),
                       int(getattr(plan, "version", 0) == 5), 0, 0) for room in plan.rooms)
        stairs = tuple(_rect(getattr(s, "rect", s)) for s in getattr(plan, "stairs", ()))
        try:
            result = project(plan.entry_x, plan.entry_y, stairs, rooms, tuple(map(_rect, plan.walls)))
        except (TypeError, OverflowError, ValueError):
            if verify:
                raise
            stats["fallback"] += 1
            return original(plan)
        if result is None:
            return original(plan)
        if verify and result != tuple(original(plan)):
            raise AssertionError(f"Interior doorway clearance differs in {plan.uid}")
        return list(result)

    scope.enter_context(patch.object(furnishing, "_protected_routes", protect))


@contextmanager
def spatial_batches(sim, client, verify=False):
    stats = dict(batches=0, errors=0, fallback=0, verified=0, steps=0, floors=0, chunks=0, dll_ns=0)
    disabled = False

    def dispatch(params, rows, size):
        nonlocal disabled
        if disabled:
            stats["fallback"] += 1
            return None
        try:
            result, elapsed = client.simulation("ws_spatial_v1", array("i", params), rows, size)
            if (len(result) != size or (not params[0] and any(x & ~101 for x in result))
                    or (params[0] == 2 and not _WALK_WORDS.issuperset(result))):
                raise ValueError("invalid spatial response")
        except (RuntimeError, OSError, EOFError, ValueError):
            if verify:
                raise
            stats["errors"] += 1
            stats["fallback"] += 1
            disabled = True
            return None
        stats["batches"] += 1
        stats["dll_ns"] += elapsed
        return result

    with ExitStack() as scope:
        _walk(scope, sim, dispatch, stats, verify)
        _routes(scope, dispatch, stats, verify)
        yield stats
