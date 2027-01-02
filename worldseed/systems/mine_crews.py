"""Local miners bring actual supplies to low or worn pumps on their work shift."""
from worldseed.core.coords import WorldPos
from .metallurgy import MetallurgySystem
from .mine_pumps import COAL, SERVICE, _occupied
from .npc_commerce import at_market
from .state import pos_key

FUEL = "core:coal"
IRON, CORD = "core:iron_bloom", "core:plant_cordage"
REACH = 96
LEASE = 360


def costs(job):
    goods = dict(SERVICE) if job & 2 else {}
    if job & 1:
        goods[FUEL] = 1
    return goods


def supplies(stocks):
    return tuple(int(stocks.get(key, 0) >= 1) for key in (FUEL, IRON, CORD))


def work_row(pump, distance, stocks):
    return [0, pump.condition, pump.fuel, distance, *supplies(stocks), 0]


def functional(world, state, pump):
    mouth = WorldPos(pump.x, pump.y)
    return (pump.enabled and not _occupied(state, pos_key(pump.x, pump.y, 0))
            and "shaft" in world.tile_at(mouth).terrain.tags
            and "shaft" in world.tile_at(mouth.moved(0, 0, -1)).terrain.tags)


def service(pump, job):
    if job & 1:
        pump.fuel += COAL
    if job & 2:
        pump.condition = 100
    pump.visits += 1


def leased(state, pump, minute):
    if pump.crew_uid and minute < pump.crew_until:
        worker = state.npcs.get(pump.crew_uid)
        key = pos_key(pump.x, pump.y, 0)
        return bool(worker and worker.alive and any(s.get("pump_key") == key
                    and s.get("service_until") == pump.crew_until for s in worker.tasks))
    return False


def _site(ai, npc):
    site = ai.settlement_physicalization.structure_by_id(npc.workplace_id)
    if site and site.function in ("mine_site", "smithy") and not site.destroyed and site.condition > 20:
        return site


def _jobs(state, site, npc, minute):
    entry = site.entrance
    if not entry:
        return []
    result = []
    for key, pump in sorted(state.mine_pumps.items()):
        if (not pump.automatic or not pump.enabled or (pump.fuel > 120 and pump.condition > 20)
                or _occupied(state, key) or leased(state, pump, minute)
                or abs(entry[0]-pump.x)+abs(entry[1]-pump.y) > REACH):
            continue
        distance = abs(npc.x-pump.x) + abs(npc.y-pump.y)
        if distance <= REACH * 2:
            result.append((key, pump, distance))
    return result


def plan(ai, npc, town, minute):
    """A single miner claims a walk. No material is debited by the planner."""
    if (not ai.commerce or not ai.mining or not npc.workplace_id or npc.z or npc.work_hours_today >= 8
            or npc.occupation != "miner" or npc.settlement_id != town.uid
            or not npc.alive or npc.age < 16 or npc.migration_uid or ai.mining.has_active_trip(npc)):
        return []
    site = _site(ai, npc)
    if not site:
        return []
    jobs = _jobs(ai.state, site, npc, minute)
    if not jobs:
        return []
    # The ore bin is tried ahead of the market. Private household stock and
    # personal equipment never pay for a public rig.
    stores = []
    if ai.storage_access:
        stores = sorted((c for c in ai.storage_access.own_storages(npc, town)
                         if c.kind == "property" and c.property_id == site.uid and any(supplies(c.items))),
                        key=lambda c: c.uid)[:4]
    candidates, rows = [], []
    for key, pump, walk in jobs:
        for store in (*stores, None):
            rows.extend(work_row(pump, walk, store.items if store else town.stocks))
            candidates.append((key, pump, store))
    result = ai.economy.industry.maintenance(len(candidates), rows)
    for i in sorted(range(len(candidates)), key=lambda i: -result[3*i+1]):
        job, _, duration = result[3*i:3*i+3]
        if not job:
            break
        key, pump, store = candidates[i]
        needed = costs(job)
        if store:
            steps = ai.storage_access.transfer_tasks(npc, store, "pump_fetch", needed)
            if not steps:
                continue
        else:
            point = ai.commerce.market_position(town)
            steps = [dict(kind="move", x=point.x, y=point.y, z=point.z, physical_path=True),
                     dict(kind="perform", action="pump_fetch")]
        steps.extend([dict(kind="move", x=pump.x, y=pump.y, z=0, exact=True, physical_path=True),
                      dict(kind="perform", action="pump_service", duration_minutes=duration)])
        pump.crew_uid, pump.crew_until = npc.uid, minute + LEASE
        for step in steps:
            step.update(profession_task=True, pump_key=key, service_job=job, mine_site=site.uid,
                        service_until=pump.crew_until)
        return steps
    return []


def cancel(state, npc, key):
    if not key:
        return
    pump = state.mine_pumps.get(key)
    if pump and pump.crew_uid == npc.uid:
        pump.crew_uid, pump.crew_until = "", 0
    npc.tasks[:] = [task for task in npc.tasks if task.get("pump_key") != key]


def _fetch(ai, npc, town, task, minute):
    depot = None
    uid = task.get("container_uid")
    if uid:
        depot = next((c for c in ai.state.containers.values() if c.uid == uid), None)
        if (not depot or depot.kind != "property" or depot.settlement_id != town.uid
                or depot.property_id != npc.workplace_id or not ai.storage_access
                or not ai.storage_access.in_reach(npc, depot)):
            return False
    elif not at_market(ai.state, ai.settlement_physicalization, npc, town, ai.commerce.market_position(town)):
        return False
    goods = ai.mining.goods
    needed = costs(task["service_job"])
    source = depot.items if depot else town.stocks
    if any(source.get(item, 0) < qty for item, qty in needed.items()):
        return False
    mass, volume = goods.inventory_load(npc)
    max_mass, max_volume = goods.carry_capacity(npc)
    for iid, qty in needed.items():
        item = goods.registry.items[iid]
        mass += item.mass_g * qty
        volume += item.volume_ml * qty
    if mass > max_mass or volume > max_volume:
        return False
    for iid in needed:
        if not goods.issue_equipment(npc, town, iid, minute, container=depot):
            return False
    return True


def perform(ai, npc, town, task, minute):
    """Recheck physical reach and the lease at both ends of each shipment."""
    key, state = task.get("pump_key"), ai.state
    pump = state.mine_pumps.get(key)
    if (not pump or not pump.automatic or not pump.enabled or pump.crew_uid != npc.uid
            or pump.crew_until <= minute or pump.crew_until != task.get("service_until")
            or npc.occupation != "miner" or not npc.alive or task.get("service_job") not in (1, 2, 3)
            or task.get("mine_site") != npc.workplace_id or task.get("completed")
            or npc.settlement_id != town.uid or not ai.mining or not _site(ai, npc)):
        cancel(state, npc, key)
        return False
    task["completed"] = True
    if task["action"] == "pump_fetch":
        # Carry authorization travels with this route through save/load.
        delivery = next((step for step in npc.tasks if step.get("action") == "pump_service"
                         and step.get("pump_key") == key and step.get("service_until") == pump.crew_until
                         and step.get("service_job") == task["service_job"]), None)
        if delivery and not delivery.get("issued") and _fetch(ai, npc, town, task, minute):
            delivery["issued"] = True
            return True
        cancel(state, npc, key)
        return False
    cancel(state, npc, key)
    if (not task.get("issued") or task["action"] != "pump_service" or npc.uid in state.interior_actors
            or (npc.x, npc.y, npc.z) != (pump.x, pump.y, 0)
            or not functional(ai.world, state, pump)):
        return False
    job = task["service_job"]
    if pump.fuel > 120:
        job &= ~1
    if pump.condition > 20:
        job &= ~2
    needed = costs(job)
    if not job or any(npc.inventory.get(i, 0) < q for i, q in needed.items()):
        return False
    for iid, qty in needed.items():
        npc.inventory[iid] -= qty
        if not npc.inventory[iid]:
            del npc.inventory[iid]
    from . import meal_quality
    meal_quality.move(state, needed, npc.uid)
    MetallurgySystem(state, ai.mining.goods.registry, ai.seed).consume_inputs(needed, npc.uid)
    service(pump, job)
    ai.mining._gain_xp(npc, "cavecraft", 3)
    if not ai.economy.representative_work(npc, town, minute):
        npc.work_hours_today = min(24, npc.work_hours_today + 1)
    npc.memories.append(dict(type="pump_service", subject=key, minute=minute, salience=12, valence=4))
    del npc.memories[:-40]
    return True
