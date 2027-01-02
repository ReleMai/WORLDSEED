"""Public and interior body queries. Belongings stay on the named person."""
from worldseed.core.coords import WorldPos
from .state import CarcassState, CreatureState, NPCState, pos_key

BODY_LIFETIME = 48 * 60


def grave(sim, person):
    if not isinstance(person, NPCState) or person.alive:
        return None
    row = sim.state.graves.get("grave:" + person.uid)
    if row and row.grave_type == "body" and 0 <= sim.clock.minute - row.death_minute < BODY_LIFETIME:
        return row
    return None


def bodies(sim, left, top, right, bottom, z, space_id=""):
    lookup = getattr(getattr(sim.state, "graves", None), "near_rect", None)
    if callable(lookup):
        for row in lookup(left, top, right, bottom, z):
            if row.grave_type != "body" or row.space_id != space_id:
                continue
            person = sim.state.npcs.get(row.person_uid)
            if grave(sim, person) is row:
                yield person, row


def floor_bodies(sim, plan):
    if not hasattr(plan, "exterior_x") or not hasattr(plan, "exterior_z"):
        return ()
    x, y = plan.exterior_x, plan.exterior_y
    return bodies(sim, x, y, x, y, plan.exterior_z, plan.uid)


def visible_floor(sim, location):
    from .illumination import indoor_actor_visible, indoor_sources, interior_ambient
    player = sim.interiors.player_presence()
    if not player or not location or player.space_id != location.space_id:
        return False
    plan = sim.interiors.current_plan()
    if not plan:
        return False
    x, y = coordinates(location)
    minute = sim.clock.minute
    return indoor_actor_visible(plan, player.x, player.y, x, y, minute,
                                ambient_light=interior_ambient(sim.environment, minute, plan), sources=indoor_sources(plan,sim))


def coordinates(location):
    return (location.local_x, location.local_y) if hasattr(location, "local_x") else (location.x, location.y)


def indoor_reach(sim, location):
    if not visible_floor(sim, location):
        return False
    from .interiors import segment_clear
    player = sim.interiors.player_presence()
    x, y = coordinates(location)
    return ((player.x-x)**2 + (player.y-y)**2 <= 1400**2 and
            segment_clear(sim.interiors.current_plan(), (player.x,player.y), (x,y), radius=1))


def seen(sim, target):
    """Resolve the exact current location. Memory and exterior anchors don't suffice."""
    if not target:
        return False
    row = grave(sim, target)
    if isinstance(target, CarcassState):
        if sim.state.carcasses.get(target.uid) is not target:
            return False
    elif isinstance(target, NPCState):
        if sim.state.npcs.get(target.uid) is not target or not target.alive and not row:
            return False
        location = row or sim.state.interior_actors.get(target.uid)
        if location and location.space_id:
            return visible_floor(sim, location)
    elif sim.state.creatures.get(target.uid) is not target:
        return False
    if "player" in sim.state.interior_actors:
        return False
    loc = row or target
    if loc.z != sim.player_pos.z or pos_key(loc.x,loc.y,loc.z) not in sim.visible_tiles_set:
        return False
    p = WorldPos(loc.x,loc.y,loc.z)
    physical = sim.settlement_physicalization
    cell = physical.cell_at(p)
    roof = sim.building.roof_at(p)
    return not (physical.shell_at(p) or (cell and (cell.room_id or cell.roof_piece_id))
                or (roof and roof.condition>0))


def reachable(sim, target):
    if not seen(sim,target):
        return False
    row = grave(sim,target)
    if "player" in sim.state.interior_actors:
        return indoor_reach(sim,row or sim.state.interior_actors.get(target.uid))
    loc = row or target
    return abs(sim.player_pos.x-loc.x)+abs(sim.player_pos.y-loc.y) <= 1


def at(sim, pos):
    for npc, row in bodies(sim,pos.x,pos.y,pos.x,pos.y,pos.z):
        if seen(sim, npc):
            yield npc
    lookup = getattr(getattr(sim.state, "carcasses", None), "near_rect", None)
    if callable(lookup):
        for carcass in lookup(pos.x,pos.y,pos.x,pos.y,pos.z):
            if seen(sim, carcass):
                yield carcass


def resolve(sim, uid):
    target = sim.state.carcasses.get(uid) or sim.state.creatures.get(uid) or sim.state.npcs.get(uid)
    if (isinstance(target, CarcassState) or grave(sim,target) or
            target and sim.state.combat_recovery.get(uid,0)>sim.clock.minute):
        if seen(sim,target):
            return target


def after(sim, target):
    """A killing hit replaces a live creature with a new stable carcass ID."""
    if isinstance(target, CreatureState) and target.uid not in sim.state.creatures:
        lookup = sim.state.carcasses.near_rect
        return next((c for c in lookup(target.x,target.y,target.x,target.y,target.z)
                     if c.source_uid==target.uid and seen(sim,c)),None)
    return resolve(sim,target.uid)
