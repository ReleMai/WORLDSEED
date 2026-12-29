"""Named residents use the same wound rules and their own carried supplies."""
from worldseed.core.rng import hash_u64
from worldseed.systems import trauma
from worldseed.systems.state import GraveState, pos_key


def injure(system, npc, minute, part, kind, damage, *, bleeding_bonus=0):
    if not npc.alive or damage <= 0:
        return
    fracture = kind == "crush" and damage >= 8
    bleed = damage // 2 + bleeding_bonus if kind in {"cut", "pierce", "bite"} else 0
    npc.hp = max(0, npc.hp - damage)
    npc.blood = max(0, npc.blood - bleed)
    npc.pain = min(100, npc.pain + damage * 2)
    tissue = "organ" if part in trauma.ORGANS and damage >= 18 else "bone" if fracture else "skin"
    trauma.record(npc.wounds, npc, minute,
                  dict(part=part, type=kind, tissue=tissue, severity=min(100, damage * 7),
                       bleeding=bleed, fracture=fracture), limit=16)
    if not npc.hp or not npc.blood:
        _death(system, npc, minute)


def work_accident(system, npc, minute, action):
    """Only a completed hazardous job under severe strain creates exposure."""
    strain = max(npc.rest, npc.hunger, npc.thirst) - 80
    hazard = {("lumberjack", "profession_resource"): "cut", ("miner", "mining_extract"): "crush",
              ("smith", "profession_process"): "burn"}.get((npc.occupation, action))
    if not hazard or strain <= 0:
        return
    roll = hash_u64(system.seed, "work-accident", npc.uid, minute, npc.occupation)
    if roll % 100 < strain:
        injure(system, npc, minute, "left_hand" if roll & 256 else "right_hand", hazard, 5 + strain // 4)


def _first_aid(npc):
    for wound in sorted(npc.wounds, key=lambda w: -w.get("bleeding", 0)):
        for iid, _ in trauma.treatments(wound):
            if npc.inventory.get(iid, 0) <= tuple(npc.equipment.values()).count(iid):
                continue
            npc.inventory[iid] -= 1
            if not npc.inventory[iid]:
                del npc.inventory[iid]
            trauma.apply_care(wound, iid, npc.skills.get("medicine", 0))
            return


def update(system, npc, minute, *, local):
    """Piggyback on the existing resident pass. No lookups in distant terrain."""
    state = system.state
    hour = minute // 60
    if npc.last_trauma_hour >= hour:
        return
    flame = None
    if local and not system._inside(npc):
        flame = getattr(state, "fires", {}).get(pos_key(npc.x, npc.y, npc.z))
    if not flame and not npc.wounds and not npc.pain and npc.blood == 100:
        return
    npc.last_trauma_hour = hour
    if flame and flame.intensity > 0:
        injure(system, npc, minute, "left_foot" if hour % 2 else "right_foot", "burn",
               max(1, flame.intensity // 8))
        if not npc.alive:
            return
    if local and not trauma.blackout(npc.wounds, minute):
        _first_aid(npc)
    # Local residents stabilize small bleeds between observations. Distant
    # residents keep the same injuries, without simulated journeys or purchases.
    rate = sum(w.get("bleeding", 0) for w in npc.wounds)
    for wound in npc.wounds:
        if wound.get("bleeding") and wound.get("severity", 0) < 70:
            wound["bleeding"] -= 1
    npc.blood = max(0, min(100, npc.blood - rate + int(not rate and npc.hunger < 75)))
    harm = trauma.heal_hour(state, npc, npc.wounds, npc.goal == "rest", npc=npc)
    npc.hp = max(0, npc.hp - harm - int(npc.blood < 50))
    if not npc.hp or not npc.blood:
        _death(system, npc, minute)


def _death(system, npc, minute):
    if not npc.alive:
        return
    state = system.state
    npc.alive = False
    if npc.uid.startswith(("bandit:","office:")):
        from .frontier_contracts import on_death
        on_death(state,npc)
    state.combat_recovery.pop(npc.uid, None)
    town = state.settlements.get(npc.settlement_id)
    if town:
        town.population = max(1, town.population - 1)
    grave = f"grave:{npc.uid}"
    actor = state.interior_actors.get(npc.uid)
    room = state.interiors.get(actor.space_id) if actor else None
    loc = (room.exterior_x,room.exterior_y,room.exterior_z) if room else (npc.x,npc.y,npc.z)
    inside = (actor.space_id,actor.x,actor.y) if room else ("",0,0)
    state.graves.setdefault(grave, GraveState(grave, npc.uid, npc.name, *loc, minute,
                                             "body", f"{npc.name}, died of injuries aged {npc.age}", *inside))
    system.history.record("death", f"{npc.name} died of injuries.", minute, npc.x // 512,
                          npc.y // 512, [npc.uid], salience=20)
