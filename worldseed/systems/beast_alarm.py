"""Local outdoor alarms. Witnesses only know the last place they saw a threat."""
from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32, derive_seed
from . import encounter, listening, party

WATCH = frozenset(("warden", "guard", "general", "scout", "soldier", "mercenary"))
FLEE, ADVANCE, STRIKE = 1, 2, 3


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
    return next((row for row in reversed(npc.memories) if row.get("type") == "beast_alarm"), None)


def valid_memory(row):
    # The subject can die or leave the active region before this memory fades.
    return (isinstance(row.get("subject"), str) and bool(row["subject"])
            and all(type(row.get(k)) is int for k in ("minute","x","y","seen","response"))
            and 0 <= row["minute"] <= row["seen"]
            and row["response"] in (FLEE, ADVANCE, STRIKE)
            and type(row.get("turn",0)) is int and row.get("turn",0) >= 0)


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
            if (gap > 8 or npc.uid.startswith("bandit:") or npc.settlement_id not in sim.state.settlements
                    or not party._ready(sim.state, npc, minute) or party.reserved(sim.state, npc.uid, minute)
                    or npc.uid in sim.state.frontier.get(npc.settlement_id, {}).get("captives", {})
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
    for (_, _, uid, npc, creature, point), weapon, action in zip(witnesses, weapons, decisions(rows)):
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
                listening.speak(sim, npc, line, tone="shout")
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


def step(sim, npc, minute):
    """Interrupt one routine step without discarding the worker's inventory or plan."""
    memory = _alarm(npc)
    if (not memory or not 0 <= minute-memory["seen"] <= 4 or npc.z
            or memory["subject"] not in sim.state.creatures
            or not party._ready(sim.state, npc, minute)):
        return False
    point = WorldPos(memory["x"], memory["y"], 0)
    flee = memory["response"] == FLEE
    if flee and party._distance(npc, point) >= 9:
        return False
    if not flee and party._distance(npc, point) <= 1:
        return True
    return party.advance(sim, npc, point, retreat=flee)
