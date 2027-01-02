"""One burn per planned smithy yard, shared by named and aggregate shifts."""
from . import charcoal, gear_slots, meal_quality, ore_quality
from .charcoal import WOOD, FUEL, SPADE


PROCESS = "core:charcoal_burn"


def yard_ids(economy, town):
    """Read existing plans only. A destroyed smithy provides no capacity."""
    physical = getattr(economy.workplace_logistics, "physicalization", None)
    if physical is None:
        physical = next((a.physicalization for a in economy.physical_labor_authorities
                         if getattr(a, "physicalization", None)), None)
    plan = physical.skeleton_for(town.uid) if physical else None
    # Unloaded yards use the same stored plan and damage projection. Never
    # generate a settlement merely to find work for a distant crew.
    read = getattr(getattr(physical, "skeleton_planner", None), "read_prepared", None)
    if not plan and read:
        plan = read(town.uid)
    if not plan:
        return ()
    sites = {s.uid for s in getattr(plan, "structures", ()) if s.function == "smithy" and not s.destroyed}
    return tuple(sorted(p.uid for p in plan.pieces if p.structure_plan_id in sites
                        and p.piece_id == "core:coal_bin_piece"))


def reserve_shift(economy, town):
    """Allocate one existing hand to a full charge or an outstanding burn."""
    if not town.labor_pool.get("general") or not town.stocks.get(SPADE):
        return
    start = (town.stocks.get(WOOD, 0) >= charcoal.WOOD_COST
             and town.stocks.get(FUEL, 0) < economy.targets.get(FUEL, 12))
    sites = yard_ids(economy, town)
    if sites and (start or any(uid in economy.state.charcoal_stacks for uid in sites)):
        town.labor_pool["general"] -= 1
        town.labor_pool["coal_man"] = 1
        town.unemployment = town.labor_pool["general"]


def _load(state, uid, owner, inventory, holder, minute):
    """Move the charge into the sealed stack only after claiming the site."""
    cost = charcoal.WOOD_COST
    if inventory.get(WOOD, 0) < cost:
        return False
    total = sum(grade * n for grade, n in ore_quality.runs(state, holder, WOOD, cost))
    if not charcoal.load(state, uid, owner, total // cost, minute):
        return False
    meal_quality.move(state, {WOOD: cost}, holder)
    inventory[WOOD] -= cost
    if not inventory[WOOD]:
        inventory.pop(WOOD)
    return True


def aggregate(economy, town, workers, minute):
    """The daily ledger may charge or shovel once per yard and labor slot."""
    state = economy.state
    if workers <= 0 or not town.stocks.get(SPADE):
        return 0
    sites = yard_ids(economy, town)
    completed = 0
    for uid in sorted(sites, key=lambda key: key not in state.charcoal_stacks):
        if workers <= 0:
            break
        if uid not in state.charcoal_stacks:
            if _load(state, uid, town.uid, town.stocks, town.uid, minute):
                workers -= 1
            continue
        spade = economy.registry.items[SPADE]
        shovel = gear_slots.tool_rating(state, economy.registry, spade, spade.quality("dig"), owner=town.uid)
        count, grade = charcoal.extract(state, uid, town.uid, shovel, 3, minute)
        if count:
            workers -= 1
            completed += 1
            town.stocks[FUEL] = town.stocks.get(FUEL, 0) + count
            meal_quality.mark(state, town.uid, FUEL, count, grade)
    return completed


def plan(system, npc, town, minute, proc):
    store = system._work_storage(npc, town)
    if not store:
        return []
    station = system._choose_station(npc, town, minute, ("coal_bin",), proc=proc)
    if not station or abs(station.x-station.use_x) + abs(station.y-station.use_y) != 1:
        return []
    uid = station.target_uid
    stack = system.state.charcoal_stacks.get(uid)
    if stack:
        if stack["owner"] != town.uid or not charcoal.ready(system.state, uid, minute):
            return []
        phase, duration = "shovel_charcoal", 15
        inputs = {SPADE: 1}
    else:
        phase, duration = "stack_wood", 25
        inputs = proc.inputs
    tasks = system._withdraw_tasks(npc, town, store, inputs, minute, proc.id)
    if tasks is None:
        # The ordinary felling job reserves and depletes the actual tree.
        if not stack and system.resources is not None:
            return system._logging_plan(npc, town, minute, proc)
        return []
    row = system.activities.reserve(npc, station, minute, duration_minutes=duration, phase=phase)
    if not row:
        return []
    tasks += system.activities._tasks_for(row, phase, on_complete="profession_charcoal")
    for task in tasks:
        task.update(profession_task=True, process_id=proc.id)
        if task["kind"] == "move":
            task.update(exact=True, physical_path=True)
    if stack:
        tasks += system._deposit_tasks(npc, store, [FUEL], proc.id)
    return tasks


def complete(system, npc, town, task, minute):
    state = system.state
    row = state.activity_reservations.get(task.get("reservation_uid"))
    if (not row or row.status != "completed" or row.actor_uid != npc.uid
            or row.settlement_id != town.uid or task.get("process_id") != PROCESS
            or npc.occupation != "coal_man" or npc.uid in state.interior_actors
            or (npc.x, npc.y, npc.z) != (row.use_x, row.use_y, row.use_z)
            or abs(row.x - npc.x) + abs(row.y - npc.y) != 1
            or row.phase != task.get("action") or system._production_completed(task)):
        return False
    proc = system.registry.settlement_processes[PROCESS]
    if not any(s.target_uid == row.target_uid for s in system._station_rows(npc, town, proc)):
        return False
    if row.phase == "stack_wood":
        if not _load(state, row.target_uid, town.uid, npc.inventory, npc.uid, minute):
            return False
    elif row.phase == "shovel_charcoal" and npc.inventory.get(SPADE, 0) > 0:
        skill = npc.skills.get("charcoal_burning", 1)
        spade = system.registry.items[SPADE]
        shovel = gear_slots.tool_rating(state, system.registry, spade, spade.quality("dig"), owner=npc.uid)
        count, grade = charcoal.extract(state, row.target_uid, town.uid, shovel, skill, minute)
        if not count:
            return False
        system._place_outputs(npc, {FUEL: count}, meal_grade=grade, minute=minute)
    else:
        return False
    system._gain_xp(npc, "charcoal_burning", 10)
    system._gain_xp(npc, "hauling", 3)
    if npc.work_assignment_day == minute // 1440:
        npc.work_hours_today = min(24, npc.work_hours_today + 1)
    return True
