"""Small outdoor parties of real named residents. No copied actors or equipment."""
from worldseed.core.coords import WorldPos
from worldseed.systems import walking, trauma
from worldseed.systems.pathfinding import local_path
from worldseed.systems.place_knowledge import willing


MAX_MEMBERS = 4
RALLY_DISTANCE = 12
TRAIL_DISTANCE = 40
ROLES = {"guard", "hunter", "mercenary", "soldier", "combat_master"}
ORDERS = {"follow", "focus", "retreat", "parley"}


def _ready(state, actor, minute):
    return (actor and actor.alive and actor.hp > 0 and
            state.combat_recovery.get(actor.uid, 0) <= minute and
            not trauma.blackout(actor.wounds,minute) and actor.uid not in state.interior_actors)


def reserved(state, uid, minute):
    return (uid in getattr(state, "player_party", ()) or uid == getattr(state, "tactical_foe", "")
            or uid in getattr(state, "tactical_support", ())
            or getattr(state, "combat_recovery", {}).get(uid, 0) > minute)


def _distance(a, b):
    return abs(a.x-b.x)+abs(a.y-b.y) if a.z == b.z else 9999


def members(sim, nearby=False):
    state = sim.state
    result = []
    for uid in state.player_party:
        npc = state.npcs.get(uid)
        if not npc or not npc.alive or npc.hp <= 0:
            continue
        if nearby and (not _ready(state,npc,sim.clock.minute)
                       or _distance(npc, sim.player_pos) > RALLY_DISTANCE):
            continue
        result.append(npc)
    return result


def enlist(sim, uid, dismiss=False):
    """Validate the offer at command time. A work lease cannot change hands."""
    state = sim.state
    npc = sim._conversation_target(uid,notify=False)
    if not npc or sim.combat_active():
        return "Speak in person when the fighting is over."
    if dismiss:
        if uid not in state.player_party:
            return "They are not travelling with you."
        state.player_party.remove(uid)
        npc.goal = "idle"
        if not state.player_party:
            command(sim,"follow")
        return f"{npc.name} leaves your party to resume their duties."
    if uid in state.player_party:
        return "Already in your party."
    if (uid not in state.introduced_npcs or npc.age < 18 or npc.occupation not in ROLES
            or not willing(state,npc) or not _ready(state,npc,sim.clock.minute)):
        return "Ask a willing adult guard or hunter you know, outdoors."
    roster = members(sim)
    if len(roster) >= MAX_MEMBERS:
        return "You already have four companions."
    if sim.npcs._protected_plan(npc,allow_guard_duty=True):
        return "Let me finish my current assignment first."
    if sim.npcs.activities:
        sim.npcs.activities.cancel_actor(uid,sim.clock.minute)
    npc.tasks.clear()
    npc.goal = "follow"
    state.player_party = [p.uid for p in roster] + [uid]
    return f"{npc.name} joins your party. They will follow you outdoors."


def advance(sim, npc, goal, *, retreat=False, avoid=None):
    """One cardinal step over prepared, legal terrain with an indexed commit."""
    minute = sim.clock.minute
    start = WorldPos(npc.x,npc.y,npc.z)
    distance = _distance(start,goal)
    if (not _ready(sim.state,npc,minute) or distance > TRAIL_DISTANCE
            or not retreat and distance <= 1):
        return False
    actors = sim.npcs
    occupied, _ = walking.traffic(sim.state,actors,start,min(TRAIL_DISTANCE, distance+8),npc.uid)
    occupied.add((sim.player_pos.x,sim.player_pos.y))
    occupied.add((goal.x,goal.y))
    if avoid is not None:
        # A resident may escape a corner but must not path through the attacker.
        occupied.add((avoid.x, avoid.y))
        if _distance(start, avoid) > 1:
            occupied.update((avoid.x+i,avoid.y+j) for i,j in ((0,1),(0,-1),(1,0),(-1,0)))

    def cost(p):
        if (p.x,p.y) in occupied or sim.world.prepared_tile_at(p) is None:
            return 0
        if not sim.environment.fluid_passable(p) and not walking.crossing_mode(
                sim.settlement_physicalization,sim.route_planner,p,minute):
            return 0
        return actors._walk_cost(npc,p,minute)

    if retreat:
        options = [start.moved(dx,dy) for dx,dy in ((0,-1),(-1,0),(1,0),(0,1))]
        choices = [(_distance(p,sim.player_pos), weight, p.y, p.x, p)
                   for p in options if _distance(p,goal)>distance and (weight:=cost(p))]
        if not choices:
            return False
        step = min(choices)[-1]
    else:
        path = local_path(start, goal, cost, max_nodes=220, goal_radius=1,
                          min_cost=walking.ROAD_COST)
        if len(path) < 2:
            return False
        step = path[1]
    if _distance(start,step) != 1 or not actors.movement_passable(npc,step,minute):
        return False
    npc.x,npc.y = step.x,step.y
    npc.fx,npc.fy = .5,.5
    actors._face_step(npc,start.x,start.y)
    actors._index_npc(npc)
    return True


def follow(sim):
    """Physical travel follows committed outdoor steps, never render frames."""
    state = sim.state
    if not state.player_party or sim.interiors.player_presence() or sim.combat_active():
        return
    if state.party_order != "follow":
        command(sim,"follow")
    roster = members(sim)
    state.player_party = [npc.uid for npc in roster]
    for npc in roster:
        distance = _distance(npc,sim.player_pos)
        if distance > TRAIL_DISTANCE and npc.z == sim.player_pos.z:
            state.player_party.remove(npc.uid)
            npc.goal = "idle"
            sim._message(f"{npc.name} loses the trail and leaves your party.")
        elif distance>2 and not sim.npcs.speaking(npc):
            advance(sim,npc,sim.player_pos)


def command(sim, order, target=None):
    state = sim.state
    if order not in ORDERS:
        return "Unknown party order."
    if order == "focus" and (not target or target.uid in state.player_party):
        return "Choose an opponent first."
    if order == "follow" and target is not None:
        # Recall is an explicit combat beat. A passive reset on disengagement
        # does not grant any free movement.
        for npc in members(sim, nearby=True):
            if _distance(npc,sim.player_pos) > 2:
                advance(sim,npc,sim.player_pos)
    state.party_order = order
    state.party_target = target.uid if target and order in {"focus", "retreat"} else ""
    return {"follow":"Your companions regroup.", "parley":"Your companions hold their weapons.",
            "retreat":"Your companions fall back.", "focus":"Your companions focus on your target."}[order]


def combat_step(sim, target, strike):
    """Resolve at most one movement OR one strike per ready, nearby companion."""
    state = sim.state
    order = state.party_order
    if (not target or order not in {"focus","retreat"} or target.uid in state.player_party
            or (state.party_target and state.party_target != target.uid)):
        return []
    report = []
    from worldseed.systems.aftermath import yielding
    for ally in members(sim,nearby=True):
        if order == "focus" and yielding(sim,target):
            command(sim,"parley")
            break
        if (target.hp <= 0 or not getattr(target,"alive",True)
                or state.combat_recovery.get(target.uid,0)>sim.clock.minute):
            break
        point = WorldPos(target.x,target.y,target.z)
        if order == "retreat":
            if advance(sim,ally,point,retreat=True):
                report.append(f"{ally.name} falls back.")
        elif _distance(ally,target) == 1:
            text = strike(ally,target)
            if text:
                report.append(text)
        elif advance(sim,ally,point):
            report.append(f"{ally.name} closes in.")
    return report


def specialty_name(sim, actor, weapon):
    from worldseed.systems.martial_training import active_form
    return active_form(sim,actor,weapon).get("name","")


def specialty_bonus(sim, actor, weapon):
    from worldseed.systems.martial_training import active_form
    rank = active_form(sim,actor,weapon).get("rank",0)
    if actor == "player":
        return rank
    from . import npc_progression
    from .martial_training import family
    technique = npc_progression.FORM_SKILLS.get(family(weapon))
    return rank + max(npc_progression.proficiency(actor, "melee"),
                      npc_progression.proficiency(actor, technique))
