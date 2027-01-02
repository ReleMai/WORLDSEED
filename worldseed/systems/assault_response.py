"""Local witnesses can physically join an assault. All IDs refer to live residents."""
from worldseed.core.coords import WorldPos
from worldseed.systems import party
from worldseed.systems.state import SecurityIncidentState, pos_key

MAX_SUPPORT = 3
SEVERITY = {"assault": 14, "plunder": 10, "coercion": 12, "execution": 40}


def opponents(state):
    if not state.tactical_foe:
        return ()
    return (state.tactical_foe, *state.tactical_support)


def disengage(state, uid=None):
    """Promote a surviving defender when one person falls or breaks contact."""
    remaining = [other for other in opponents(state) if other != uid] if uid else []
    state.tactical_foe = remaining[0] if remaining else ""
    state.tactical_support = remaining[1:]
    if uid is None or state.party_target == uid:
        state.party_order = "follow"
        state.party_target = ""


def connection(npc, victim):
    """Identity is a relationship, never just two matching empty home IDs."""
    if (npc.uid == victim.spouse_uid or victim.uid == npc.spouse_uid
            or victim.uid in npc.children or victim.uid in npc.parents
            or npc.uid in victim.children or npc.uid in victim.parents
            or victim.uid in npc.kinship or npc.uid in victim.kinship
            or npc.family_uid and npc.family_uid == victim.family_uid):
        return "family"
    if npc.occupation == "guard" and (
            npc.settlement_id == victim.settlement_id or npc.faction_id and npc.faction_id == victim.faction_id):
        return "guard"
    if (npc.migration_uid and npc.migration_uid == victim.migration_uid
            or npc.workplace_id and npc.workplace_id == victim.workplace_id
            or npc.home_id and npc.home_id == victim.home_id):
        return "group"
    relation = npc.relationships.get(victim.uid, {})
    if relation.get("trust",0) >= 35 or relation.get("affection",0) >= 25:
        return "friend"
    if npc.faction_id and npc.faction_id == victim.faction_id:
        return "faction"
    return ""


def _witnesses(sim, victim):
    """A nearby cry can turn heads. Never recruit through walls or across floors."""
    inside = sim.interiors.player_presence() if getattr(sim, "interiors", None) else None
    if inside:
        from .interiors import segment_clear
        plan = sim.interiors.current_plan()
        for uid, actor in sim.interiors.actors_in_space(inside.space_id):
            npc = sim.state.npcs.get(uid)
            if (not npc or npc is victim or not npc.alive or npc.hp <= 0
                    or sim.state.combat_recovery.get(uid, 0) > sim.clock.minute):
                continue
            distance = (actor.x - inside.x)**2 + (actor.y - inside.y)**2
            if (plan and distance <= 8000**2 and
                    segment_clear(plan, (inside.x, inside.y), (actor.x, actor.y), radius=1)):
                yield npc, distance
        return
    point = WorldPos(victim.x,victim.y,victim.z)
    seen = set(sim.stealth.witnesses(sim.player_pos,sim.clock.minute))
    cache = {}
    for npc in sim.npcs.nearby_npcs(point,8):
        if npc is victim or not party._ready(sim.state,npc,sim.clock.minute):
            continue
        gap = party._distance(npc,victim)
        if gap > 8 or (npc.uid not in seen and gap > 3):
            continue
        origin = WorldPos(npc.x,npc.y,npc.z)
        if (not sim.stealth.visible_from(origin,point,cache)
                or not sim.stealth.visible_from(origin,sim.player_pos,cache)):
            continue
        yield npc, gap


def report(sim, victim, kind):
    """Only an awake victim or real witnesses can identify a perpetrator."""
    state = sim.state
    victim_identifies = kind in {"assault", "coercion"}
    witnesses = [victim.uid] if victim_identifies else []
    candidates = []
    order = ("family", "guard", "friend", "group", "faction")
    from .road_parties import escort
    companions = escort(sim,victim)
    for npc,gap in _witnesses(sim,victim):
        bond = "group" if npc.uid in companions else connection(npc,victim)
        if npc.uid in state.player_party and bond != "family":
            continue
        witnesses.append(npc.uid)
        if npc.uid in state.interior_actors and npc.occupation in ("guard","warden","general"):
            row=state.watch.setdefault(npc.settlement_id,{})
            row.update(alarm=sim.clock.minute+30,chase=sim.clock.minute+24,speaker="",item="")
            from .listening import speak
            speak(sim,npc,"Stand down! Guards!",tone="shout",emoji="!")
        if (npc.uid in state.interior_actors or not bond or npc.uid in opponents(state) or npc.age < 18
                or npc.hp <= 32 or sim.npcs._protected_plan(npc,allow_guard_duty=True)
                or party._distance(npc,sim.player_pos) > 8
                or pos_key(npc.x,npc.y,npc.z) not in sim.visible_tiles_set):
            continue
        candidates.append((order.index(bond),gap,npc.uid,bond))
    if victim.settlement_id in state.settlements and witnesses:
        town = victim.settlement_id
        severity = SEVERITY[kind]
        uid = state.uid("security")
        state.security_incidents[uid] = SecurityIncidentState(
            uid,town,victim.property_id,"player",kind,sim.clock.minute,severity,True,witnesses[:16])
        state.player_crime_heat[town] = min(100,state.player_crime_heat.get(town,0)+severity)
    for _,_,uid,bond in sorted(candidates):
        if len(opponents(state)) >= MAX_SUPPORT + 1:
            break
        helper = state.npcs[uid]
        who = helper.name if uid in state.introduced_npcs else "A bystander"
        if uid in state.player_party:
            state.player_party.remove(uid)
            sim._message(f"{who} leaves your party to protect their family.")
        else:
            reason = {"family":"protect their family", "guard":"stop the assault",
                      "group":"protect their group", "friend":"defend a friend",
                      "faction":"defend an ally"}[bond]
            sim._message(f"{who} steps in to {reason}.")
        if state.tactical_foe:
            state.tactical_support.append(uid)
        else:
            state.tactical_foe = uid
        resent(helper,10)
    if kind != "execution":
        resent(victim,20 if kind == "assault" else 15)


def resent(npc, loss):
    relation = npc.relationships.setdefault("player",{})
    relation["trust"] = max(-100,relation.get("trust",0)-loss)
