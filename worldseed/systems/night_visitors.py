"""One bounded surface encounter per solar night, independent of animal herds."""
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.state import CreatureState, pos_key

# Two persistent encounter slots, including saves from before the new species.
KINDS = ("core:ash_hound", "core:briar_wight")
ALTERNATES = ("core:rime_tusk", "core:lantern_widow")


def _hunter(seed,night,slot,base):
    # Keep the introductory pair. Afterwards vary each habitat family by night.
    if night <= 0 or hash_u64(seed,"night-hunter",night,slot,base)%2 == 0:
        return base
    return ALTERNATES[KINDS.index(base)]


def _towns(physical):
    if physical is None:
        return ()
    return tuple(skeleton.plan.atlas_bounds for uid in physical.active_settlement_ids
                 if (skeleton:=physical.skeleton_for(uid)) and skeleton.plan.atlas_bounds)


def _inside(x,y,towns):
    return any(l<=x<=r and t<=y<=b for l,t,r,b in towns)


def _outskirts(seed,night,slot,p,towns):
    """Sample prepared approaches beyond a town without generating distant cells."""
    for l,t,r,b in towns:
        if not (l<=p.x<=r and t<=p.y<=b):
            continue
        for i in range(16):
            n = hash_u64(seed,"night-edge",night,slot,i)
            drift,gap = n%21-10,2+(n>>8)%4
            yield ((l-p.x-gap,drift),(r-p.x+gap,drift),
                   (drift,t-p.y-gap),(drift,b-p.y+gap))[(i+slot)%4]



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
    physical = getattr(sim,'settlement_physicalization',None)
    towns = _towns(physical)
    sheltered = _inside(p.x,p.y,towns)
    reach = 36 if sheltered else 15
    occupied = {(n.x,n.y) for n in sim.npcs.nearby_npcs(p,reach+1) if n.alive}
    occupied.update((c.x, c.y) for c in state.creatures.near_rect(p.x-reach,p.y-reach,p.x+reach,p.y+reach,0))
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
            offsets = tuple(_offsets(sim.seed,night,slot))
            if sheltered:
                offsets += tuple(_outskirts(sim.seed,night,slot,p,towns))
        for dx, dy in offsets:
            if not 10 <= abs(dx)+abs(dy) <= reach:
                continue
            x, y = p.x+dx, p.y+dy
            if (x, y) in occupied or _inside(x,y,towns):
                continue
            q = WorldPos(x, y)
            if physical and getattr(physical.cell_at(q),"settlement_id",""):
                continue
            tile = sim.world.prepared_tile_at(q)
            if tile is None or not tile.terrain.passable or "water" in tile.terrain.tags:
                continue
            if (not sim.building.passable(q) or sim.resources.blocks_movement(q)
                    or not sim.environment.fluid_passable(q) or sim.property_security.blocks_player(q)):
                continue
            if native and _native_kind(tile.terrain_id) == native and native in sim.registry.species:
                sid = native
            if opening_sites is None:
                sid = _hunter(sim.seed,night,slot,sid)
            sp = sim.registry.species[sid]
            uid = identity(night, slot)
            state.creatures[uid] = CreatureState(uid, sid, x, y, 0, sp.max_hp, stamina=sp.stamina,
                behavior="calm" if sheltered else "pursue", alertness=65 if sheltered else 100,
                last_threat_turn=-1 if sheltered else sim.turn,
                threat_x=None if sheltered else p.x, threat_y=None if sheltered else p.y,
                threat_z=None if sheltered else 0)
            occupied.add((x, y))
            spawned = True
            break
    if spawned:
        if opening_sites:
            dx,dy = opening_sites[0].x-p.x, opening_sites[0].y-p.y
            direction = (("east" if dx>0 else "west") if abs(dx)>=abs(dy)
                         else ("south" if dy>0 else "north"))
            sim._message(f"A dry crackle approaches from the {direction}. Night creatures burn away at sunrise.")
        elif sheltered:
            sim._message("Something stirs beyond the last houses. Night creatures burn away at sunrise.")
        else:
            sim._message("A dry crackle moves through the dark. Night creatures burn away at sunrise.")
