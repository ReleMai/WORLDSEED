"""Named fishers, trappers, gatherers and keepers use resident resources and real cargo."""
from __future__ import annotations

from functools import lru_cache

from worldseed.core.coords import WorldPos
from worldseed.core.rng import PCG32, derive_seed, hash_u64
from .activities import ActivityAffordance
from .crafting_ingredients import resolve_recipe_inputs
from .npc_metabolism import work_minutes
from .population_cycle import needs_identity
from .state import pos_key

# Occupation, activity, skill, base minutes. Labor and payment remain with Economy.
JOBS = {
    "core:fishing_catch": ("fisher", "fishing", "fishing", 35),
    "core:hunting": ("hunter", "hunt_game", "hunting", 30),
    "core:livestock_husbandry": ("herder", "tend_livestock", "husbandry", 40),
    "core:herbalism": ("healer", "gather_herbs", "foraging", 15),
    "core:fiber_gathering": ("farmer", "gather_fiber", "foraging", 33),
    "core:clay_gathering": ("miner", "dig_clay", "mining", 16),
}
PRODUCTS = {"core:sheep": "core:sheep_wool_locks", "core:chicken": "core:egg", "core:cow": "core:milk"}
PEN_GOODS = frozenset((*PRODUCTS.values(),"core:feather"))


def supports(jobs, npc, town, proc):
    if npc.occupation != JOBS[proc.id][0]:
        return False
    if proc.id == "core:livestock_husbandry":
        return jobs.activities.supports_physical_work(npc, town)
    if proc.id == "core:fishing_catch":
        return jobs.fishing is not None
    if proc.id == "core:hunting":
        return jobs.ecology is not None
    return hasattr(jobs.resources, "prepared_feature_at")


def cargo(jobs, proc):
    if proc.id == "core:fishing_catch":
        return {fish.item_id for fish in jobs.registry.fish.values()}
    if proc.id == "core:hunting":
        return {item for spec in jobs.registry.species.values() if spec.mass_kg <= 25
                for item in spec.carcass}
    if proc.id == "core:livestock_husbandry":
        return PEN_GOODS
    return set(proc.outputs)


@lru_cache(maxsize=1)
def _ring():
    """A fixed search around one assigned workplace. Never load a chunk."""
    return sorted(((dx, dy) for dx in range(-16, 17) for dy in range(-16, 17)
                   if abs(dx)+abs(dy) <= 16), key=lambda p: (abs(p[0])+abs(p[1]), p[1], p[0]))


def _approach(jobs, pos):
    for dx,dy in ((0,-1), (-1,0), (1,0), (0,1)):
        p = pos.moved(dx,dy)
        if jobs.activities._position_available(p.x, p.y, 0):
            return p
    return None


def _small_game(jobs, animal):
    spec = jobs.registry.species.get(animal.species_id)
    herd = jobs.state.cohorts.get(animal.cohort_key)
    return bool(spec and spec.carcass and spec.mass_kg <= 25 and spec.diet != "carnivore"
                and herd and herd.count > 4 and not animal.domestic and animal.hp > 0
                and not needs_identity(animal, spec))


def _patch(jobs, pos, minute, good):
    feature = jobs.resources.prepared_feature_at(pos, minute)
    if feature and feature.stage == "mature":
        plant = jobs.registry.resources[feature.feature_id]
        if good == "core:clay_lump":
            if good in plant.yields and "clay" in plant.tags and not plant.required_tool_power:
                return plant
            return None
        tags = {"medical", "herb"} if good == "core:medicinal_herb" else {"fibrous_plant"}
        if (any(tags.issubset(jobs.registry.items[i].tags) for i in plant.yields)
                and not plant.required_tool_power
                and not {"natural_container", "tree"}.intersection(plant.tags)):
            return plant


def _targets(jobs, npc, town, minute, proc):
    if proc.id == "core:hunting":
        query = getattr(jobs.state.creatures, "near_rect", None)
        if query:
            animals = query(npc.x-30, npc.y-30, npc.x+30, npc.y+30, 0)
            for animal in sorted(animals, key=lambda a: (abs(npc.x-a.x)+abs(npc.y-a.y), a.uid)):
                if _small_game(jobs, animal):
                    yield WorldPos(animal.x,animal.y,0), animal.uid, jobs.registry.species[animal.species_id].carcass
        return
    origin = jobs._logging_origin(npc, town)
    for dx, dy in _ring():
        pos = origin.moved(dx,dy)
        if proc.id == "core:fishing_catch":
            region = jobs.fishing.prepared_region_at(pos)
            if region and _method(jobs, npc, region):
                yield pos, f"fishing:{pos.x}:{pos.y}", cargo(jobs, proc)
        elif patch := _patch(jobs, pos, minute, proc.priority_good):
            yield pos, f"natural-resource:{pos.x}:{pos.y}:0:{patch.id}", set(patch.yields) | set(proc.outputs)


def _pen_animals(jobs, town, pen):
    for species in pen.livestock_species_ids[:3]:
        for index in range(2):
            animal = jobs.state.creatures.get(f"livestock:{town.uid}:{pen.uid}:{species}:{index}")
            if (animal and animal.domestic and animal.hp > 0 and not animal.z
                    and animal.pen_id == pen.uid and animal.settlement_id == town.uid
                    and (animal.x, animal.y) in pen.cells):
                yield animal


def farm_help(jobs, npc, town, minute, storage):
    """A farmer between field jobs can book a farm's actual trough for a feeding."""
    skeleton = jobs.physicalization.skeleton_for(town.uid)
    proc = jobs.registry.settlement_processes.get("core:livestock_husbandry")
    if not skeleton or not proc or not storage:
        return []
    for pen in skeleton.parcels:
        if getattr(pen, "purpose", "") != "animal_pen" or not getattr(pen, "livestock_species_ids", ()):
            continue
        if not any(a.last_product_day < minute//1440 or a.hunger >= 40 for a in _pen_animals(jobs,town,pen)):
            continue
        for piece in skeleton.pieces:
            if piece.structure_plan_id not in pen.structure_ids:
                continue
            definition = jobs.registry.settlement_pieces.get(piece.piece_id)
            if not definition or "water" not in definition.tags or definition.workplace_role != "herder":
                continue
            use = jobs.activities._use_position(piece)
            if (not use or use[:2] not in pen.cells
                    or abs(use[0]-piece.x) + abs(use[1]-piece.y) != 1):
                continue
            site = ActivityAffordance(f"affordance:work:{piece.uid}", "work", town.uid, piece.uid,
                                      "fixture", "farmer", piece.x,piece.y,0,*use, tags=("water",))
            steps = plan(jobs,npc,town,minute,proc,storage,helper=(pen,site))
            if steps:
                return steps
    return []


def plan(jobs, npc, town, minute, proc, storage, helper=None):
    if not storage:
        return []
    role, action, skill, duration = JOBS[proc.id]
    withdraw = []
    if role == "herder":
        withdraw = jobs._withdraw_tasks(npc,town,storage,proc.inputs,minute,proc.id)
        if withdraw is None:
            # No borrowed feed. A thirsty herd still benefits from trough duty.
            return [] if helper else jobs.activities.plan_work(npc, town, minute)
        if helper:
            pen, site = helper
            row = jobs.activities.reserve(npc,site,minute,duration_minutes=work_minutes(npc,duration),
                                          phase="husbandry")
            if not row:
                return []
            row.metadata.update(pen_id=pen.uid, farm_help=True)
            steps = jobs.activities._tasks_for(row, action)
        else:
            steps = jobs.activities.plan_work(npc, town, minute)
        if not steps:
            return []
        goals = PEN_GOODS
    else:
        for pos, uid, goals in _targets(jobs,npc,town,minute,proc):
            use = _approach(jobs, pos)
            if use is None:
                continue
            site = ActivityAffordance(f"affordance:{uid}", action, town.uid, uid, "outdoor",
                                      role, pos.x,pos.y,0,use.x,use.y,0, tags=(action,))
            effort = work_minutes(npc, max(8, duration - npc.skills.get(skill, 0)))
            row = jobs.activities.reserve(npc, site, minute, duration_minutes=effort, phase=action)
            if row:
                steps = jobs.activities._tasks_for(row, action)
                break
        else:
            return []
    for step in steps:
        step.update(profession_task=True, process_id=proc.id)
        if step["kind"] == "move":
            step.update(exact=True, physical_path=True)
        else:
            step["on_complete"] = "profession_outdoor"
    return withdraw + steps + jobs._deposit_tasks(npc,storage,sorted(goals),proc.id)


def _method(jobs, npc, region):
    held = npc.equipment.get("hand", "")
    gear = jobs.registry.items.get(held) if npc.inventory.get(held) else None
    tags = gear.tags if gear else ()
    method = "net" if "fishing_net" in tags else "spear" if "fishing_spear" in tags else "hand"
    if "fishing_rod" in tags and any(npc.inventory.get(i) and "fishing_line" in jobs.registry.items[i].tags
                                     for i in npc.inventory if i in jobs.registry.items):
        method = "rod"
    if region.depth != "shallow" and method != "rod" and held != "core:port_net":
        return ""
    return method


def _fish(jobs, npc, pos, minute):
    system = jobs.fishing
    region = system.prepared_region_at(pos)
    if not region:
        return None
    method = _method(jobs,npc,region)
    if not method:
        return {}
    rng = PCG32(derive_seed(jobs.seed, "npc-fishing", npc.uid, pos.x, pos.y, minute))
    candidates = [fish for fish in jobs.registry.fish.values() if method in fish.methods]
    fish = system._weighted_fish(candidates, region, "", rng)
    if not fish:
        return {}
    key = f"{region.uid}:{fish.id}"
    pressure = jobs.state.fishing_pressure.get(key, 0)
    base = {"hand":18, "spear":28, "net":42, "rod":34}[method]
    chance = base + 4*npc.skills.get("fishing", npc.skills.get("fishcraft", 1)) + region.productivity//7
    if rng.randbelow(100) >= max(5, min(92, chance - fish.rarity//3 - pressure*2)):
        return {}
    count = 2 if method == "net" and fish.schooling > 1 else 1
    jobs.state.fishing_pressure[key] = min(25, pressure + 2*count)
    return {fish.item_id: count}


def _prepare_harvest(jobs, proc, output):
    """Convert only the plants picked on this trip. Keep all unused material."""
    if proc.id == "core:herbalism":
        for iid in tuple(output):
            if {"medical","herb"}.issubset(jobs.registry.items[iid].tags):
                amount = output.pop(iid)
                output[proc.priority_good] = output.get(proc.priority_good,0) + amount
    elif proc.id == "core:fiber_gathering":
        recipe = jobs.registry.recipes.get("core:strip_fibrous_plants")
        inputs = resolve_recipe_inputs(recipe, output, jobs.registry) if recipe else None
        if inputs:
            for iid, qty in inputs.items():
                output[iid] -= qty
                if not output[iid]:
                    del output[iid]
            for iid, qty in recipe.outputs.items():
                output[iid] = output.get(iid,0) + qty


def _tend(jobs, npc, town, row, proc, minute):
    skeleton = jobs.physicalization.skeleton_for(town.uid)
    pen = next((p for p in skeleton.parcels if p.uid == row.metadata.get("pen_id")
                and p.purpose == "animal_pen"), None) if skeleton else None
    if not pen or any(npc.inventory.get(i, 0) < qty for i, qty in proc.inputs.items()):
        return None
    if npc.occupation == "farmer":
        if not any(p.uid == row.target_uid and p.structure_plan_id in pen.structure_ids for p in skeleton.pieces):
            return None
    elif npc.workplace_id not in pen.structure_ids:
        return None
    animals = [a for a in _pen_animals(jobs,town,pen) if abs(a.x-npc.x)+abs(a.y-npc.y) == 1]
    if not animals:
        return None
    day = minute//1440
    animal = min(animals, key=lambda a: (a.last_product_day, -a.hunger, a.uid))
    if animal.last_product_day == day and animal.hunger < 40:
        return {}
    for iid, qty in proc.inputs.items():
        npc.inventory[iid] -= qty
        if not npc.inventory[iid]:
            del npc.inventory[iid]
    animal.hunger = max(0, animal.hunger-35)
    animal.thirst = max(0, animal.thirst-20)
    if animal.last_product_day >= day or animal.hunger > 50 or animal.thirst > 50:
        return {}
    animal.last_product_day = day
    product = PRODUCTS.get(animal.species_id)
    if not product:
        return {}
    if animal.species_id == "core:chicken" and hash_u64(jobs.seed,"molting-hen",animal.uid,day) % 4 == 0:
        return {product:1, "core:feather":1}
    return {product: 2 if animal.species_id == "core:sheep" and npc.inventory.get("core:bone_hand_shears") else 1}


def complete(jobs, npc, town, task, minute):
    row = jobs.state.activity_reservations.get(task.get("reservation_uid"))
    proc = jobs.registry.settlement_processes.get(task.get("process_id"))
    helper = (npc.occupation == "farmer" and proc and proc.id == "core:livestock_husbandry"
              and row and row.metadata.get("farm_help"))
    if (not proc or proc.id not in JOBS or (proc.occupation != npc.occupation and not helper)
            or not row or row.status != "completed" or row.actor_uid != npc.uid
            or row.settlement_id != town.uid or npc.uid in jobs.state.interior_actors
            or (npc.x,npc.y,npc.z) != (row.use_x,row.use_y,0)
            or abs(npc.x-row.x)+abs(npc.y-row.y) != 1 or row.z or jobs._production_completed(task)):
        return False
    role, action, skill, _ = JOBS[proc.id]
    pos = WorldPos(row.x,row.y,0)
    if role == "herder":
        if row.phase != "husbandry":
            return False
        output = _tend(jobs,npc,town,row,proc,minute)
    elif row.activity != action:
        return False
    elif role == "fisher":
        output = _fish(jobs,npc,pos,minute)
    elif role == "hunter":
        animal = jobs.state.creatures.get(row.target_uid)
        if not animal or not _small_game(jobs,animal) or (animal.x,animal.y,animal.z) != (pos.x,pos.y,0):
            return False
        output = {}
        chance = 25 + 6*npc.skills.get(skill,1)
        if hash_u64(jobs.seed,"npc-small-game",npc.uid,animal.uid,minute)%100 < chance:
            jobs.ecology.record_individual_death(animal)
            del jobs.state.creatures[animal.uid]
            output = jobs.registry.species[animal.species_id].carcass
    else:
        patch = _patch(jobs,pos,minute,proc.priority_good)
        if not patch or row.target_uid != f"natural-resource:{pos.x}:{pos.y}:0:{patch.id}":
            return False
        output = {iid: lo + hash_u64(jobs.seed,"npc-resource-yield",npc.uid,pos.x,pos.y,minute,iid) % (hi-lo+1)
                  for iid,(lo,hi) in patch.yields.items()}
        _prepare_harvest(jobs, proc, output)
        jobs.state.resource_depletion[pos_key(pos.x,pos.y,0)] = minute
        jobs.resources.revision += 1
    if output is None:
        return False
    jobs._mark_production_completed(task)
    jobs._place_outputs(npc, output)
    jobs._gain_xp(npc, skill, 10 if output else 2)
    if npc.work_assignment_day == minute // 1440:
        npc.work_hours_today = min(24, npc.work_hours_today + 1)
    return True
