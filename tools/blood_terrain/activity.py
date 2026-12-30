"""Live NPC selection. Keep only one prepared query window and one geometry result."""
from __future__ import annotations

from array import array
from contextlib import contextmanager, ExitStack
from unittest.mock import patch

from tools.blood_terrain.worker import MAX_ACTORS
from worldseed.systems.lod import LODSystem


@contextmanager
def activity_batches(sim, client, verify=False):
    ai = sim.npcs
    original = ai.tick_managed_npcs
    index = ai._index_npc
    rebuild = ai.rebuild_spatial_index
    stats = dict(queries=0, windows=0, batches=0, actors=0, verified=0, fallback=0, errors=0, dll_ns=0)
    key = previous = tiers = None
    candidates = []
    disabled = False

    def update(npc):
        nonlocal key
        before = ai._npc_spatial_positions.get(npc.uid)
        index(npc)
        if before != ai._npc_spatial_positions.get(npc.uid):
            key = None

    def reset():
        nonlocal key
        key = None
        rebuild()

    def window(pos, radius):
        # Reuse exactly the same 16-cell buckets as indexed_npcs_in_rect.
        # Keep bucket references, never a snapshot of life or task state.
        rows = []
        for z in range(pos.z - radius // 96, pos.z + radius // 96 + 1):
            if z not in ai._npc_spatial_level_counts:
                continue
            for by in range((pos.y - radius) // 16, (pos.y + radius) // 16 + 1):
                for bx in range((pos.x - radius) // 16, (pos.x + radius) // 16 + 1):
                    bucket = ai._npc_spatial_buckets.get((bx, by, z))
                    if bucket:
                        if len(rows) + len(bucket) > MAX_ACTORS:
                            return None
                        rows.extend((uid, bucket, z) for uid in bucket)
        rows.sort(key=lambda pair: ai._npc_spatial_order[pair[0]])
        return rows

    def select(player_pos):
        nonlocal key, previous, tiers, candidates, disabled
        stats["queries"] += 1
        lod = ai.lod
        if disabled or type(lod) is not LODSystem or (lod.A_RADIUS, lod.B_RADIUS) != (64, 256):
            stats["fallback"] += 1
            return original(player_pos)
        # Only bucket membership is cached. Sub-bucket motion changes the
        # relative coordinates, and any task can change while an actor rests.
        query = (player_pos.x // 16, player_pos.y // 16, player_pos.z)
        if query != key:
            candidates = window(player_pos, lod.B_RADIUS)
            key = query
            stats["windows"] += 1
        if candidates is None:
            stats["fallback"] += 1
            return original(player_pos)
        rows = []
        positions = array("i")
        actors = ai.state.npcs
        inside = ai.state.interior_actors
        for uid, bucket, level in candidates:
            npc = bucket.get(uid)
            if npc is None or actors.get(uid) is not npc or not npc.alive or npc.z != level or uid in inside:
                continue
            dx, dy, dz = npc.x - player_pos.x, npc.y - player_pos.y, npc.z - player_pos.z
            if (type(dx) is not int or type(dy) is not int or type(dz) is not int
                    or max(abs(dx), abs(dy), abs(dz)) > 1024):
                stats["fallback"] += 1
                return original(player_pos)
            positions.extend((dx, dy, dz))
            rows.append(npc)
        if rows and positions != previous:
            try:
                tiers, ns = client.activity(lod.A_RADIUS, lod.B_RADIUS, positions)
            except (OSError, ValueError, RuntimeError, EOFError):
                if verify:
                    raise
                disabled = True
                stats["errors"] += 1
                return original(player_pos)
            previous = positions
            stats["batches"] += 1
            stats["actors"] += len(rows)
            stats["dll_ns"] += ns
        # Tier A is unconditional. Python owns profession, journey and door
        # exceptions for the surrounding tier and the exact execution order.
        result = tuple(npc for npc, tier in zip(rows, tiers, strict=True)
                       if tier == 1 or (tier == 2 and ai._tick_managed(npc, player_pos))) if rows else ()
        if verify:
            expected = original(player_pos)
            if tuple(map(id, result)) != tuple(map(id, expected)):
                raise AssertionError(f"NPC tick order differs at {player_pos}")
            stats["verified"] += 1
        return result

    with ExitStack() as scope:
        scope.enter_context(patch.object(ai, "tick_managed_npcs", select))
        scope.enter_context(patch.object(ai, "_index_npc", update))
        scope.enter_context(patch.object(ai, "rebuild_spatial_index", reset))
        # Simulation stores these bound methods before the preview starts.
        # Birth, promotion and migration must invalidate even an empty window.
        for name in ("family", "disease", "migration", "settlement_population"):
            system = getattr(sim, name, None)
            if getattr(system, "npc_index", None) == index:
                scope.enter_context(patch.object(system, "npc_index", update))
        try:
            yield stats
        finally:
            # A callback borrowed during play must never call a stopped worker.
            disabled = True
            client = candidates = previous = tiers = None
