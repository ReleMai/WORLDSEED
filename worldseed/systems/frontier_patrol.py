"""Fixed-tick patrols at active frontier posts. No private road or actor roster."""
from __future__ import annotations

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from . import encounter, fighting, frontier_raids, npc_trauma, outlaws, party, trauma
from .hex_path import distance

# The lookout uses the stave at close quarters. These are melee exchanges,
# so no free arrows are created or ranged shots resolved through cover.
BLOWS = {
    "chieftain": fighting.Move("Captain's riposte","thrust","pierce",138,6,137,6),
    "raider": fighting.Move("Hook and draw","swing","cut",125,2,120,3),
    "outrider": fighting.Move("Saddle cleave","overhead","cut",164,-7,160,4),
    "gaoler": fighting.Move("Gaoler's cuff","swing","blunt",96,7,119,2,True),
    "fence": fighting.Move("Thorn thrust","thrust","pierce",110,8,114,5),
    "lookout": fighting.Move("Bowstave jab","jab","blunt",91,10,104,0,True),
}
PATROL_POSTS = {"guardhouse","scout_lodge","captain_pavilion","raider_tent","loot_tent"}


def strike(npc):
    return BLOWS.get(npc.occupation,fighting.JAB)


def _sight(sim,npc,point):
    start = WorldPos(npc.x,npc.y,npc.z)
    # Avoid asking the normal LOS ray to realize a chunk at the simulation edge.
    return (point.z==npc.z and distance(npc,point)<=10
            and all(sim.world.prepared_tile_at(p) for p in sim._bresenham(start,point))
            and sim._visible_from(start,point))


def _can_challenge(sim,npc,d,minute):
    if minute<d["truce"] or sim.state.tactical_foe or npc.uid in d["captives"] or npc.hp<18:
        return False
    if npc.uid.startswith("bandit:"):
        return (not d["member"] and not d["cleared"]
                and npc.occupation in ("lookout","chieftain","outrider")
                and sim.state.player_faction_reputation.get(d["faction"],0)<8)
    return 20<=d["heat"]<65


def _release_stale(sim,d,minute):
    # The previous speaker can die, leave the active tick radius, go inside
    # or lose sight. A different member may be the next one to take a turn.
    if not d["parley"]:
        return
    from .frontier_actions import nearby
    speaker = nearby(sim,d["parley"],True)
    if (not speaker or not _can_challenge(sim,speaker,d,minute)
            or sim.state.player_stealth_mode and speaker.uid not in sim.stealth.witnesses(sim.player_pos,minute)):
        d["parley"] = ""


def _player(sim,npc,d,minute,bandit):
    if not bandit and (d["town"] in sim.state.watch or d["member"] or sim.state.player_bounties):
        # The civic watch uses its own identification and search state.
        return False
    p = sim.player_pos
    if distance(p,npc)>8 or not encounter.visible(sim,npc):
        return False
    if sim.state.player_stealth_mode and npc.uid not in sim.stealth.witnesses(p,minute):
        return False
    if outlaws.hostile(sim,npc):
        if distance(p,npc)>4:
            _walk(sim,npc,d,minute,p,"pursue")
        elif not sim.state.tactical_foe:
            npc.tasks.clear()
            d["parley"] = ""
            sim.state.tactical_support.clear()
            sim.state.tactical_foe = npc.uid
            sim._message("A raider moves to intercept you." if bandit else "The watch moves to arrest you.")
        return True
    if distance(p,npc)>4 or not _can_challenge(sim,npc,d,minute):
        return False
    if not d["parley"]:
        d["parley"] = npc.uid
    if d["parley"]==npc.uid:
        npc.tasks.clear()
        return True
    return False


def _opponent(sim,npc,bandit,minute):
    p = WorldPos(npc.x,npc.y,npc.z)
    candidates = []
    for other in sim.npcs.nearby_npcs(p,8):
        if bandit:
            if other.occupation not in ("guard","scout","general") or other.uid.startswith("bandit:"):
                continue
        elif not other.uid.startswith("bandit:"):
            continue
        if party.reserved(sim.state,other.uid,minute) or not party._ready(sim.state,other,minute):
            continue
        if _sight(sim,npc,WorldPos(other.x,other.y,other.z)):
            candidates.append((distance(npc,other),other.uid,other))
    return min(candidates)[2] if candidates else None


def _capture(sim,d,npc,other,bandit):
    """A surrender at the cell entrance replaces this adjacent melee strike."""
    from . import custody
    if (other.hp>=18 or other.uid in d["captives"] or other.uid==d.get("chief")
            or other.uid not in d["roster"] or npc.uid not in d["roster"]
            or outlaws.company(sim.state,other) is not d or not other.backstory.get("post")):
        return False
    # Leave civic and camp staff, the courier and the bounty target alone.
    recruits = ("guard","scout") if bandit else ("raider","outrider","lookout")
    site = "stockade" if bandit else "prison"
    if other.occupation not in recruits or site not in d["sites"]:
        return False
    door = WorldPos(*d["doors"][site])
    if distance(other,door)>1 or not _sight(sim,other,door):
        return False
    # Never create a new jail, bypass a lock or send a roadside captive
    # to a distant cell because another district has a similar building.
    building = d["sites"][site]
    plan = sim.state.interiors.get("interior:"+building)
    entrance = sim.property_security.door_at(door)
    if (not plan or plan.function!=site or not entrance
            or entrance.settlement_id!=d["town"] or entrance.property_id!=building
            or plan.door_uid!=entrance.uid or sim.property_security.blocks_actor(door,npc.uid)):
        return False
    seen = encounter.visible(sim,npc) and encounter.visible(sim,other)
    if not custody.hold(sim,d,site,other.uid):
        return False
    other.tasks.clear()
    other.goal = other.routine_phase = "captive"
    if d["parley"]==other.uid:
        d["parley"] = ""
    if seen:
        sim._message(f"The {npc.occupation} takes the wounded {other.occupation} into the {site}.")
    return True


def _clash(sim,npc,other,minute):
    # Recovery time and armor still matter in a fight the player only watches.
    weapon,move = encounter.npc_move(sim,npc)
    if minute%max(2,move.delay//40):
        return
    skill = npc.skills.get("melee",0)
    roll = hash_u64(sim.seed,"frontier-clash",minute,npc.uid,other.uid)
    if roll%100>=max(12,min(92,68+move.aim+skill*3-npc.pain//3)):
        return
    part = trauma.REGIONS[(roll//100)%len(trauma.REGIONS)]
    guard = max(0,fighting.armor_at(sim,other,part)-move.penetration)
    power = ((weapon.weapon_damage if weapon else 4)+skill//2)*move.power//100
    damage = max(1,power-guard//3)
    if move.stun:
        damage = min(damage,max(0,other.hp-1))
    if encounter.visible(sim,npc) and encounter.visible(sim,other):
        sim._emit_visual_effect("melee",WorldPos(npc.x,npc.y),WorldPos(other.x,other.y),
            weapon_id=weapon.id if weapon else "",mode="standard",hit=True,
            ally=npc.uid,opponent=other.uid,motion=move.motion)
    npc_trauma.injure(sim.npcs,other,minute,part,move.kind,damage)


def _walk(sim,npc,d,minute,point,goal):
    """Retain the ordinary cached walk so continuous and tiled motion agree."""
    npc.goal = goal
    if point is None or distance(npc,point)<=1:
        npc.tasks.clear()
        npc.routine_phase = goal
        return
    task = npc.tasks[0] if npc.tasks else {}
    if not task.get("frontier_patrol") or (task["x"],task["y"])!=(point.x,point.y):
        npc.tasks[:] = [dict(kind="move",x=point.x,y=point.y,z=0,
                             physical_path=True,frontier_patrol=True)]
    sim.npcs.execute_tick(npc,sim.state.settlements[d["town"]],minute,sim.player_pos)


def _beat(sim,npc,d,minute,bandit):
    physical = sim.settlement_physicalization
    points = []
    if bandit:
        names = ("captain_pavilion","raider_tent","loot_tent","stockade")
    else:
        names = ("guardhouse","scout_lodge","prison","treasury")
        points.extend(physical.watch_posts.get(d["town"],()))
    for name in names:
        if point:=d["doors"].get(name):
            point=WorldPos(*point)
            if bandit and physical.camp_tents.get(d["town"]):
                # A sentry stands off the main aisle. Leaving the last
                # approach clear lets a carrier reach the store entrance.
                offset=2 if hash_u64(sim.seed,"camp-post",npc.uid,name)%2 else -2
                watch=point.moved(offset,2)
                if physical.passable(watch):
                    point=watch
            points.append(point)
    if npc.occupation in ("outrider","lookout","scout"):
        # The road is shared with trade. Use its nearest prepared approach,
        # rather than drawing a shortcut between a camp and a far settlement.
        for trace in physical.caravan_roads.values():
            if trace.cells:
                point = min((trace.cells[0],trace.cells[-1]),
                            key=lambda xy:abs(xy[0]-npc.x)+abs(xy[1]-npc.y))
                if distance(npc,WorldPos(*point))<=52:
                    points.append(WorldPos(*point))
    if points:
        offset = hash_u64(sim.seed,"frontier-beat",npc.uid)
        return points[(minute//45+offset)%len(points)]


def outside(sim,npc,minute):
    post = npc.backstory.get("post")
    if post not in PATROL_POSTS or not npc.uid.startswith(("bandit:","office:")):
        return False
    d = outlaws.company(sim.state,npc)
    if not d or d["town"] not in sim.state.settlements:
        return False
    _release_stale(sim,d,minute)
    if (getattr(sim,"_hex_travelling",False) or npc.uid in d["captives"] or npc.z
            or party.reserved(sim.state,npc.uid,minute) or not party._ready(sim.state,npc,minute)):
        return True
    bandit = npc.uid.startswith("bandit:")
    if npc.hp<18:
        _walk(sim,npc,d,minute,WorldPos(*d["doors"][post]),"retreat")
    elif _player(sim,npc,d,minute,bandit):
        return True
    elif other:=_opponent(sim,npc,bandit,minute):
        _walk(sim,npc,d,minute,WorldPos(other.x,other.y),"fight")
        if distance(npc,other)<=1 and not _capture(sim,d,npc,other,bandit):
            _clash(sim,npc,other,minute)
    else:
        target = None
        if bandit and npc.occupation in ("raider","outrider"):
            target = frontier_raids.objective(sim,npc,d,minute,_sight)
        if target:
            _walk(sim,npc,d,minute,target,"raid")
        elif bandit and npc.backstory.get("bunk"):
            post,goal = frontier_raids.duty(sim,npc,d,minute)
            _walk(sim,npc,d,minute,post or _beat(sim,npc,d,minute,bandit),goal)
        else:
            _walk(sim,npc,d,minute,_beat(sim,npc,d,minute,bandit),"patrol")
    return True
