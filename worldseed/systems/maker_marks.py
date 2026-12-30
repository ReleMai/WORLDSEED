"""Quality records attach to completed equipment. No item is created by grading."""
from worldseed.core.rng import hash_u64
from .artifacts import ArtifactSystem
from .careers import trade_key
from .regional_markets import WORKMANSHIP


def grade(economy, town, npc, reservation, process, minute):
    rank = min(10, max(0, npc.skills.get(trade_key(npc.occupation), 0)))
    tools = sum(1 for iid in npc.equipment.values() if iid in economy.registry.items
                and "tool" in economy.registry.items[iid].tags)
    station = min(9, max(0, int(reservation.metadata.get("work_bonus", 0))) + 2*tools)
    support = min(6, town.council.get("craft", 0)//8 + town.labor_pool.get(npc.occupation, 0)//4)
    variation = hash_u64(economy.seed, "makers-mark", npc.uid, process.id, minute) % 9
    return economy.regional_calculation(WORKMANSHIP, [(rank, station, town.founding_prosperity,
                                                       support, town.food_stress, variation)])[0]


def stamp(economy, town, npc, reservation, process, minute, output):
    """Keep up to eight representative pieces per maker, reserving a slot for a masterwork."""
    state, reg = economy.state, economy.registry
    if not town.founding_population or npc.occupation not in {"smith", "carpenter", "tanner", "weaver"}:
        return
    candidate = next((reg.items[i] for i, qty in output.items()
                      if qty and i in reg.items and (reg.items[i].weapon_damage or reg.items[i].armor
                                                  or "tool" in reg.items[i].tags)), None)
    if not candidate:
        return
    marks = sum(a.creator == npc.uid for a in state.artifacts.values())
    if marks >= 8:
        return
    quality = grade(economy, town, npc, reservation, process, minute)
    if marks >= 7 and quality < 90:
        return
    components = {"body": {"material": candidate.material or "unknown", "quality": quality, "condition": 100},
                  "crafting": {"quality_version": 1, "process": process.id, "site": npc.workplace_id}}
    gear = ArtifactSystem(state, reg, economy.seed).create(candidate.id, npc.uid, minute,
            quality_hint=quality, components_override=components, owner=npc.uid)
    if quality >= 90:
        gear.name = f"{gear.name} · {town.name} {gear.uid.split(':')[-1]}"
        economy.history.record("masterwork", f"{npc.name} completed {gear.name}.", minute, town.region_x,
                               town.region_y, [town.uid, npc.uid, gear.uid], salience=45)
    else:
        gear.name = f"{candidate.name} · {town.name} workshop"


def meal_priority(commerce, town, npc, process):
    """A supplied kitchen can favor elaborate dishes from the actual recipe catalog."""
    if (npc.occupation not in ("cook", "baker") or not town.founding_population
            or town.food_stress >= 40 or town.wealth < town.population*3):
        return 0
    rank = npc.skills.get(trade_key(npc.occupation), 0)
    complexity = len(process.inputs)
    if complexity < 2 or rank < complexity:
        return 0
    item = commerce.registry.items.get(process.priority_good)
    if not item or item.calories <= 0:
        return 0
    return min(18, (rank+town.founding_prosperity//20) * min(3, complexity-1))
