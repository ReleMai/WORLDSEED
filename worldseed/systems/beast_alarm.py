"""Local outdoor alarms. Witnesses only know the last place they saw a threat."""
from worldseed.core.coords import WorldPos
from worldseed.core.daylight import responses
from worldseed.core.rng import PCG32, derive_seed
from . import encounter, listening, party

WATCH = frozenset(("warden", "guard", "general", "scout", "soldier", "mercenary"))
FLEE, ADVANCE, STRIKE = 1, 2, 3
PURSUIT_MINUTES = 4
SHELTER_MINUTES = 20


def decisions(rows):
    """Resolve nerve and reach after line of sight. Same integers in Blood."""
    result = []
    for gap, health, resolve, danger in rows:
        if health < 25 or resolve + health // 4 < danger:
            result.append(FLEE)
        else:
            result.append(STRIKE if gap == 1 else ADVANCE)
    return result


def _weapon(sim, npc):
    for slot in ("hand", "sidearm"):
        key = npc.equipment.get(slot)
        item = sim.registry.items.get(key)
        if item and npc.inventory.get(key, 0) and item.weapon_damage > 0 and item.range <= 1:
            return item


def _nerve(npc, weapon):
    if npc.age < 16:
        return 0
    return (100 if npc.occupation in WATCH else
            12 + 24 * bool(weapon) + 15 * ("brave" in npc.traits or npc.occupation == "hunter")
            + min(20, npc.skills.get("melee", 0) * 2))


def _alarm(npc):
    return next((row for row in reversed(getattr(npc, "memories", ())) if row.get("type") == "beast_alarm"), None)


def alert(npc, minute, *, duration=PURSUIT_MINUTES):
    memory = _alarm(npc)
    if memory and 0 <= minute-memory["seen"] <= duration:
        return memory


def valid_memory(row):
    # The subject can die or leave the active region before this memory fades.
    return (isinstance(row.get("subject"), str) and bool(row["subject"])
            and all(type(row.get(k)) is int for k in ("minute","x","y","seen","response"))
            and 0 <= row["minute"] <= row["seen"]
            and row["response"] in (FLEE, ADVANCE, STRIKE)
            and type(row.get("turn",0)) is int and row.get("turn",0) >= 0)


def dangerous(species):
    return (species and species.combat_style in ("solitary_predator", "pack_predator")
            and species.damage >= 8 and max(species.aggression, species.defensive_aggression) >= 55)


def _resident(sim, npc, minute):
    return (not npc.uid.startswith("bandit:") and npc.settlement_id in sim.state.settlements
            and party._ready(sim.state, npc, minute) and not party.reserved(sim.state, npc.uid, minute)
            and npc.uid not in sim.state.frontier.get(npc.settlement_id, {}).get("captives", {}))


def engage(sim, animal, species):
    """A close visible resident can provoke a predator independently of player sight."""
    if (animal.z or animal.domestic or not dangerous(species) or encounter.hostile(sim, animal)
            or animal.uid == sim.state.tactical_foe or animal.hp <= species.max_hp//2
            or animal.pain >= 45 or animal.blood < 65 or animal.stamina < 8
            or animal.behavior in ("flee","wounded_flee","disengage","retreat_home")):
        return False
    point = WorldPos(animal.x,animal.y,0)
    radius = min(6, species.vision, max(0, party._distance(point,sim.player_pos)-1))
    if radius < 1:
        return False
    cache, choices = {}, []
    for npc in sim.npcs.nearby_npcs(point,radius):
        gap = party._distance(npc,point)
        if not 1 <= gap <= radius or not _resident(sim,npc,sim.clock.minute):
            continue
        # The danger zone grows with aggression. A defender closing to
        # intervene takes precedence over a civilian at the same distance.
        if gap > 2 + max(species.aggression,species.defensive_aggression)//20:
            continue
        goal = WorldPos(npc.x,npc.y,0)
        if sim.stealth.visible_from(point,goal,cache):
            choices.append((gap,npc.occupation not in WATCH,npc.uid,npc,goal))
    if not choices:
        return False
    gap, _, _, npc, goal = min(choices)
    animal.behavior = "confront"
    if gap > 1:
        def allowed(p):
            return (p != sim.player_pos and party._distance(p,goal) < gap
                    and sim.world.prepared_tile_at(p) is not None
                    and not sim.settlement_physicalization.shell_at(p)
                    and not any(n.alive and n.uid not in sim.state.interior_actors
                                for n in sim.npcs.nearby_npcs(p,0)))
        sim.hunting._move_one(animal,species,goal,sim.turn,sim.clock.minute,allowed=allowed)
    else:
        from .npc_trauma import injure
        animal.behavior = "maul"
        animal.facing_dx, animal.facing_dy = goal.x-point.x, goal.y-point.y
        animal.stamina = max(0,animal.stamina-8)
        seen = encounter.visible(sim,npc) and encounter.visible(sim,animal)
        armor = sum(item.armor for key in set(npc.equipment.values())
                    if (item := sim.registry.items.get(key)) and npc.inventory.get(key))
        damage = max(1,species.damage-armor)
        injure(sim.npcs,npc,sim.clock.minute,"torso","bite",damage)
        if seen:
            sim._message(f"{species.name} attacks {npc.name} for {damage} HP.")
    return True


def respond(sim, creatures):
    """An actor facing a pack responds to one visible threat per combat turn."""
    minute = sim.clock.minute
    cache, nearest = {}, {}
    for creature in creatures:
        if (creature.z or creature.domestic or creature.hp <= 0 or creature.uid not in sim.state.creatures
                or creature.species_id not in sim.registry.species or encounter.recovering(sim,creature)):
            continue
        point = WorldPos(creature.x, creature.y, creature.z)
        for npc in sim.npcs.nearby_npcs(point, 8):
            gap = party._distance(npc, point)
            if (gap > 8 or not _resident(sim,npc,minute)
                    or not sim.stealth._awake(npc, minute)):
                continue
            previous = nearest.get(npc.uid)
            if previous and previous[:2] <= (gap, creature.uid):
                continue
            if gap > 3 and gap > sim.stealth.observer_range(npc, minute):
                continue
            if sim.stealth.visible_from(WorldPos(npc.x, npc.y, npc.z), point, cache):
                nearest[npc.uid] = gap, creature.uid, npc.uid, npc, creature, point
    if not nearest:
        return
    witnesses = sorted(nearest.values())[:16]
    weapons, rows = [], []
    for gap, _, _, npc, creature, _ in witnesses:
        weapon = _weapon(sim,npc)
        weapons.append(weapon)
        danger = min(100, 44 + creature.hp // 4 + 8 * (creature.behavior == "charge"))
        rows.append((gap, npc.hp, _nerve(npc, weapon), danger))
    calls = set()
    for (_, _, uid, npc, creature, point), weapon, action in zip(witnesses, weapons, responses(rows, decisions)):
        if creature.uid not in sim.state.creatures:
            continue
        memory = _alarm(npc)
        if memory and memory.get("turn") == sim.turn:
            continue
        if not memory or memory["subject"] != creature.uid or minute - memory["minute"] >= 10:
            memory = dict(type="beast_alarm", subject=creature.uid, minute=minute, valence=-1, salience=5)
            npc.memories.append(memory)
            del npc.memories[:-40]
            fleeing = action == FLEE
            if fleeing not in calls:
                name = sim.registry.species[creature.species_id].name
                line = f"Guards! {name} behind me!" if fleeing else f"{name}! Get behind me!"
                if listening.speak(sim, npc, line, tone="shout"):
                    # A warning interrupts any queued market banter.
                    sim.heard_speech = tuple(s for s in sim.heard_speech if s.tone in ("shout","pain"))
                calls.add(fleeing)
            if fleeing:
                watch = sim.state.watch.setdefault(npc.settlement_id, {})
                if watch.get("chase", 0) <= minute:
                    watch.update(search=minute+8, x=point.x, y=point.y)
        memory.update(x=point.x, y=point.y, response=action, seen=minute)
        if action != STRIKE:
            continue
        memory["turn"] = sim.turn
        npc.facing_dx, npc.facing_dy = point.x-npc.x, point.y-npc.y
        rng = PCG32(derive_seed(sim.seed, "town-beast-defence", uid, creature.uid, sim.turn))
        damage = 3 + 5 * bool(weapon) + min(5, npc.skills.get("melee", 0)) + rng.randbelow(4)
        observed = encounter.visible(sim,creature) and encounter.visible(sim,npc)
        sim.combat.wound_creature(creature, None, sim.turn, "torso", weapon, damage,
                                  weapon.damage_type if weapon else "blunt", "defence", rng, 0,
                                  source="Town defender", record_damage=observed)
        if observed and creature.uid not in sim.state.creatures:
            sim._message("A defender brings down the attacking beast.")


def shelter(sim, npc, point):
    """Walk to the resident's real front door and secure only their private home."""
    if not npc.home_id:
        return False
    security = sim.property_security
    doors = [d for d in security.doors_for_property(npc.home_id)
             if d.role == "entrance" and d.z == npc.z]
    if not doors:
        return False
    door = min(doors,key=lambda d: (party._distance(npc,d),d.uid))
    target = WorldPos(door.x,door.y,door.z)
    if party._distance(npc,target)>1:
        return party.advance(sim,npc,target,avoid=point)
    if not sim.interiors.enter_npc(npc,door.uid):
        return False
    plan = sim.state.interiors[sim.state.interior_actors[npc.uid].space_id]
    if plan.function == 'residence':
        secured = False
        if not door.locked:
            secured, _ = security.set_locked_with_key(door.uid,npc.uid,True)
        if door.locked:
            sim.interiors.door_open_until.pop(door.uid, None)
        if (secured and party._distance(sim.player_pos,target)<=6
                and not sim.interiors.player_presence()):
            sim._message("A latch snaps shut inside the house.")
    return True


def step(sim, npc, minute):
    """Interrupt one routine step without discarding the worker's inventory or plan."""
    # A resident can still be on the way home after the predator leaves
    # sight. A guard should abandon pursuit once the sighting goes stale.
    memory = alert(npc, minute, duration=SHELTER_MINUTES)
    if (not memory or npc.z
            or (memory["response"] != FLEE and memory["subject"] not in sim.state.creatures)
            or not party._ready(sim.state, npc, minute)):
        return False
    point = WorldPos(memory["x"], memory["y"], 0)
    flee = memory["response"] == FLEE
    if flee and shelter(sim,npc,point):
        return True
    if minute-memory["seen"] > PURSUIT_MINUTES:
        return False
    if flee and (memory["subject"] not in sim.state.creatures or party._distance(npc, point) >= 9):
        return False
    if not flee and party._distance(npc, point) <= 1:
        return True
    return party.advance(sim, npc, point, retreat=flee)
