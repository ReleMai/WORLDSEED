"""Read heat from the job occupying this exact fixture, independently of its art."""
from .smith_shop import SMELTER, FURNACE

KILN = "core:kiln_piece"
FORGES = (FURNACE, "core:forge_piece")
HEATED = frozenset((SMELTER, KILN, *FORGES))
DRAFT_MINUTES = 2


def burning(state, minute, uid, piece):
    """One hot shelf lights the whole kiln. Cooling alone needs no fire."""
    if piece == KILN:
        from .kilns import FIRING
        return any(job and job["cracked"] is None and 0 <= minute-job["start"] < FIRING
                   for job in getattr(state, "kiln_loads", {}).get(uid, ()))
    work = getattr(state, "smith_work", {})
    if work.get("stage") == "fire":
        return piece in FORGES and work["uid"] == uid
    # A committed melt hands the crucible straight to the tongs. Its draft
    # briefly lingers at the paid fire, never on a carried pot or a nearby oven.
    return (piece in (SMELTER, *FORGES) and work.get("stage") == "crucible" and work.get("hot_uid") == uid
            and 0 <= minute-work["last"] < DRAFT_MINUTES)


def outdoor(sim, cell, piece):
    if piece not in HEATED or not cell or getattr(cell,"room_id","") or getattr(cell,"roof_piece_id",""):
        return False
    from .pottery import fixture_uid
    uid = fixture_uid(cell, piece)
    state, minute = sim.state, sim.clock.minute
    if burning(state, minute, uid, piece):
        return True
    reservations = getattr(state, "activity_reservations", {})
    if not reservations:
        return False
    # Use the same local actor index as movement. A reservation for later
    # in the shift doesn't burn fuel and shouldn't light a station.
    x, y = cell.x, cell.y
    for npc in sim.npcs.indexed_npcs_in_rect(x-2, y-2, x+2, y+2, 0):
        if not npc.alive or npc.uid in state.interior_actors:
            continue
        for task in npc.tasks:
            row = reservations.get(task.get("reservation_uid"))
            if (row and row.actor_uid == npc.uid and row.target_uid == uid
                    and row.status == "active" and not row.metadata.get("space_id")
                    and (row.expires_minute < 0 or minute <= row.expires_minute)
                    and row.started_minute <= minute < row.started_minute + row.duration_minutes):
                return True
    return False
