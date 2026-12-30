"""Bounded local geometry. Neither actor permissions nor inventories are cached."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from functools import lru_cache
from unittest.mock import patch

from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey, WorldPos
from worldseed.systems import interior_furnishing as furnishing, walking
from worldseed.systems.ai import NPCSystem
from worldseed.systems.building import BuildingSystem
from worldseed.systems.interior_state import InteriorRect
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem
from worldseed.systems.resources import ResourceSystem
from worldseed.world.world import World

_GATES = {"entrance", "yard_gate", "field_gate", "pen_gate"}


def _plan_rows(plan, x0, y0):
    rows = array("i")
    pieces = plan.registry.settlement_pieces
    cells = plan._cells
    for y in range(y0 - 1, y0 + 17):
        for x in range(x0 - 1, x0 + 17):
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

    @lru_cache(maxsize=96)
    def layout(revision, x, y):
        matrix = _plan_rows(physical, x, y)
        result = dispatch([0], matrix, 256)
        if result is None:
            return None
        if verify:
            for i, mask in enumerate(result):
                p = WorldPos(x + i % 16, y + i // 16, 0)
                if (bool(mask & 1) != physical.clears_natural_feature(p)
                        or bool(mask & 4) == physical.passable(p, True)):
                    raise AssertionError(f"Physical layout differs at {p}")
            stats["verified"] += 1
        return result

    @lru_cache(maxsize=64)
    def chunk(x, y):
        return ChunkKey(x, y, 0)

    def cost(npc, p, minute, wet=False):
        if type(p) is not WorldPos or p.z or state.homesteads:
            return original(npc, p, minute, wet)
        x, y = p.x, p.y
        grid = layout(physical.revision - registered, x & ~15, y & ~15)
        if grid is None:
            return original(npc, p, minute, wet)
        mask = grid[(y & 15) * 16 + (x & 15)]
        # Doors, crossings, active hazards and edits always use the live query.
        if mask & 64:
            return original(npc, p, minute, wet)
        key = walking.pos_key(x, y, 0)
        if key in state.structures or key in state.containers or key in state.fires or key in state.fluids:
            return original(npc, p, minute, wet)
        ck = chunk(x // 32, y // 32)
        resident = world.cache.peek(ck)
        answer = 0
        if resident is not None:
            offset = (y & 31) * 32 + (x & 31)
            tile = resident.terrain[offset]
            terrain = terrains[tile]
            blocked = False
            if terrain.passable and not mask & 1 and key not in state.crops and key not in state.soils:
                season = resources._season()
                placement = resources._feature_chunk_cache.get((ck.x, ck.y, season))
                if placement is None:
                    return original(npc, p, minute, wet)
                # Preserve both LRU touches in their original order. In
                # comparison mode the reference call below performs them.
                if not verify:
                    world.cache.get(ck)
                    resources._load_prepared_feature_chunk(ck.x, ck.y, season)
                fid = placement[offset]
                feature = catalog.get(fid)
                if feature and feature.blocks_movement and (not feature.terrains or ids[tile] in feature.terrains):
                    blocked = (key not in state.resource_depletion or resources._feature_view(fid, p).stage == "mature")
            if terrain.passable and not blocked and not mask & 4:
                answer = (walking.ROAD_COST if mask & 32 and "water" not in terrain.tags else
                          walking.ground_cost(state, physical, p, terrain.tags, "", wet))
        if verify and original(npc, p, minute, wet) != answer:
            raise AssertionError(f"Step cost differs at {p}")
        stats["steps"] += 1
        return answer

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
    stats = dict(batches=0, errors=0, fallback=0, verified=0, steps=0, floors=0, dll_ns=0)
    disabled = False

    def dispatch(params, rows, size):
        nonlocal disabled
        if disabled:
            stats["fallback"] += 1
            return None
        try:
            result, elapsed = client.simulation("ws_spatial_v1", array("i", params), rows, size)
            if len(result) != size or (not params[0] and any(x & ~101 for x in result)):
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
