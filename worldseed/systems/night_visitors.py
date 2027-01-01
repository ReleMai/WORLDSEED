"""One bounded surface encounter per solar night, independent of animal herds."""
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.state import CreatureState, pos_key

KINDS = ("core:ash_hound", "core:briar_wight")


def _native_kind(terrain):
    if terrain in ("core:sand", "core:scrub", "core:rock", "core:coastal_gravel"):
        return "core:ash_hound"
    if terrain in ("core:forest", "core:berry_thicket", "core:wetland", "core:riverbank",
                   "core:floodplain", "core:salt_marsh", "core:tidal_flat", "core:shore"):
        return "core:briar_wight"
    return None


def identity(night, slot):
    return f"night:{night}:{slot}"


def _offsets(seed, night, slot):
    for attempt in range(24):
        roll = hash_u64(seed, "night-visitors", night, slot, attempt)
        yield roll % 29 - 14, (roll >> 12) % 29 - 14


def update(sim, *, offline=False, opening_sites=None):
    state = sim.state
    now = sim.clock.minute
    day, tod = divmod(now, 1440)
    sun = sim.environment.lighting.at(now)
    night = day if tod >= sun.sunset_minute else day - 1
    last = state.last_monster_night
    # Check both stable slots even if the player is underground or an entire
    # season elapsed between turns. No walk over distant creatures or dates.
    if last >= -1 and (last < night or (last < day and tod >= sun.sunrise_minute)):
        state.last_monster_night = -2
        burned = 0
        for slot in range(len(KINDS)):
            c = state.creatures.pop(identity(last, slot), None)
            if c is None:
                continue
            sim.combat.release_projectiles(c)
            if state.player_aim_target == c.uid:
                sim.combat.clear_aim()
            if offline or sim.interiors.player_presence() is not None:
                continue
            p = sim.player_pos
            if (p.z == c.z and abs(p.x-c.x)+abs(p.y-c.y) <= 16
                    and pos_key(c.x,c.y,c.z) in sim.visible_tiles_set):
                spot = WorldPos(c.x,c.y,c.z)
                sim._emit_visual_effect('dawn_burn', spot, spot, minute=now)
                burned += 1
        if burned:
            sim._message("A night creature burns to ash in the first light." if burned == 1
                         else "The night creatures burn to ash in the first light.")
    if offline or sun.phase != "night" or last == night:
        return
    p = sim.player_pos
    if p.z != 0 or sim.interiors.player_presence() is not None:
        return
    # One attempt per night, including an obstructed campsite. Never hunt for
    # a valid spawn by generating more world or rerolling on every step.
    state.last_monster_night = night
    occupied = {(n.x, n.y) for n in sim.npcs.nearby_npcs(p, 24) if n.alive}
    occupied.update((c.x, c.y) for c in state.creatures.near_rect(p.x-16,p.y-16,p.x+16,p.y+16,0))
    # Both ends must suit the same hunter. Habitat edges, forest clearings
    # and the introductory encounter keep a mixed pair.
    native = None
    if opening_sites is None and getattr(sim.world, "settlement_plan_version", 0) >= 25:
        ground = sim.world.prepared_tile_at(p)
        if ground is not None:
            native = _native_kind(ground.terrain_id)
    spawned = False
    for slot, sid in enumerate(KINDS):
        sp = sim.registry.species.get(sid)
        if sp is None:
            continue
        if opening_sites is not None and slot < len(opening_sites):
            site = opening_sites[slot]
            offsets = ((site.x-p.x, site.y-p.y),)
        else:
            offsets = _offsets(sim.seed, night, slot)
        for dx, dy in offsets:
            if not 10 <= abs(dx)+abs(dy) <= 15:
                continue
            x, y = p.x+dx, p.y+dy
            if (x, y) in occupied:
                continue
            q = WorldPos(x, y)
            tile = sim.world.prepared_tile_at(q)
            if tile is None or not tile.terrain.passable or "water" in tile.terrain.tags:
                continue
            if (not sim.building.passable(q) or sim.resources.blocks_movement(q)
                    or not sim.environment.fluid_passable(q) or sim.property_security.blocks_player(q)):
                continue
            if native and _native_kind(tile.terrain_id) == native and native in sim.registry.species:
                sid, sp = native, sim.registry.species[native]
            uid = identity(night, slot)
            state.creatures[uid] = CreatureState(uid, sid, x, y, 0, sp.max_hp, stamina=sp.stamina,
                behavior="pursue", alertness=100, last_threat_turn=sim.turn,
                threat_x=p.x, threat_y=p.y, threat_z=0)
            occupied.add((x, y))
            spawned = True
            break
    if spawned:
        if opening_sites:
            dx,dy = opening_sites[0].x-p.x, opening_sites[0].y-p.y
            direction = (("east" if dx>0 else "west") if abs(dx)>=abs(dy)
                         else ("south" if dy>0 else "north"))
            sim._message(f"A dry crackle approaches from the {direction}. Night creatures burn away at sunrise.")
        else:
            sim._message("A dry crackle moves through the dark. Night creatures burn away at sunrise.")
