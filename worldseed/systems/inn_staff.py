"""A real household member takes each vacant bar, then commutes through its doors."""
from collections import Counter

from worldseed.core.rng import PCG32, derive_seed
from .names import person_name
from .state import NPCState


def hire(skeleton, residents, recruits=()):
    sites = sites_for(skeleton)
    if not sites:
        return
    staff = {n.workplace_id for n in residents if n.alive and n.occupation == "innkeeper"}
    pool = [n for n in recruits if n.alive and n.age >= 18 and not n.workplace_id
            and n.occupation not in ("guard", "merchant", "sailor", "dock_porter") and not n.employment]
    # Upgrading an occupied town may offer its unemployed adults jobs. Do
    # not replace an existing trade, break a haul or relocate a resident.
    pool.extend(n for n in residents if n.alive and n.age >= 18 and n.occupation == "unemployed"
                and not n.workplace_id and not n.employment and not n.assigned_process_id
                and not any(t.get("reservation_uid") or t.get("storage_task") for t in n.tasks))
    count = Counter(n.occupation for n in (*residents, *recruits) if n.alive and n.age >= 16)
    for site in sites:
        if site.uid in staff or not pool:
            continue
        worker = min(pool, key=lambda n: (n.occupation != "unemployed", count[n.occupation] <= 1,
                                          abs(n.x-site.entrance[0])+abs(n.y-site.entrance[1]), n.uid))
        count[worker.occupation] -= 1
        pool.remove(worker)
        worker.occupation = "innkeeper"
        worker.workplace_id = site.uid


def upgrade_staff(seed, state, town, skeleton, residents):
    """Established saves can have every normal identity slot filled and no jobseekers."""
    hire(skeleton, residents)
    vacant = min(town.population, skeleton.plan.housing_capacity) - len(residents)
    staffed = {n.workplace_id for n in residents if n.occupation == "innkeeper" and n.alive}
    newcomers = []
    # Full housing can still support the counter by moving a spare cook
    # from a shared kitchen. Keep its last worker and any live job intact.
    cooks = [n for n in residents if n.alive and n.occupation == "cook" and n.age >= 18]
    kitchen = Counter(n.workplace_id for n in cooks)
    for site in sites_for(skeleton):
        uid = "npc:innkeeper:" + site.uid
        if site.uid in staffed or uid in state.npcs:
            continue
        if vacant <= 0:
            eligible = (n for n in cooks if kitchen[n.workplace_id] > 1 and n.occupation == "cook"
                        and not n.employment and not n.assigned_process_id and not n.migration_uid
                        and not any(t.get("reservation_uid") or t.get("storage_task") for t in n.tasks))
            worker = min(eligible, key=lambda n: (abs(n.x-site.entrance[0]) + abs(n.y-site.entrance[1]),
                                                  n.uid), default=None)
            if worker:
                kitchen[worker.workplace_id] -= 1
                worker.occupation = "innkeeper"
                worker.workplace_id = site.uid
            continue
        rng = PCG32(derive_seed(seed, "innkeeper", town.uid, site.uid))
        newcomers.append(NPCState(uid, person_name(rng), 20 + rng.randbelow(41), "innkeeper",
                                  ["kind"], town.x, town.y, 0, town.uid, town.faction_id,
                                  workplace_id=site.uid, wealth=0))
        vacant -= 1
    return newcomers


def sites_for(skeleton):
    return sorted((s for s in skeleton.structures if s.function == "inn" and getattr(s, "enclosed", False)
                   and not s.destroyed and getattr(s, "entrance", None)), key=lambda s: s.uid)


def entrance(sim, npc):
    doors = sim.property_security.doors_for_property(npc.workplace_id)
    return min((d for d in doors if d.role == "entrance"),
               key=lambda d: (abs(d.x-npc.x)+abs(d.y-npc.y), d.uid), default=None)


def commute(sim, npc):
    door = entrance(sim, npc)
    if not door:
        return []
    return [dict(kind="move", x=door.x, y=door.y, z=door.z, exact=True, physical_path=True,
                 interior_work_door_uid=door.uid, bar_shift=True)]


def open_at_generation(sim, newcomers):
    from .npc_schedule import schedule_at
    for npc in newcomers:
        if npc.occupation != "innkeeper" or not schedule_at(npc, sim.seed, sim.clock.minute).is_work:
            continue
        door = entrance(sim, npc)
        if not door:
            continue
        original = npc.x, npc.y, npc.z
        npc.x, npc.y, npc.z = door.x, door.y, door.z
        if not sim.interiors.enter_work_npc(npc, door.uid):
            npc.x, npc.y, npc.z = original


def serve(system, npc, plan, actor, minute):
    from .npc_schedule import schedule_at
    if not schedule_at(npc, system.sim.seed, minute).is_work or npc.hp < 30:
        system._workplace_tick(npc, actor, plan, minute, leaving=True)
        return
    if (npc.hunger >= 24 and npc.family_uid in system.state.households
            and minute - actor.last_meal_minute >= 120
            and staff_meal(system, npc, plan, actor, minute)):
        return
    if actor.action != "serving":
        # A blocked or older taproom can still serve from its original table.
        counters = (f for kind in ("core:tavern_counter_piece", "core:small_table_piece")
                    for f in plan.furniture if f.piece_id == kind)
        point = next((p for f in counters if (p := system.fixture_target(plan, f))), None)
        if point:
            actor.target_x, actor.target_y = point
            system._household_route(plan, actor, point)
        actor.action = "serving"
    if actor.waypoints:
        system._walk_inside(npc, plan, actor)


def staff_meal(system, npc, plan, actor, minute):
    """Walk to the working pantry for a shift meal and a portion for the trip home."""
    from . import household_meals, stolen_goods, taverns
    from .physical_goods import SettlementPhysicalGoodsSystem
    sim = system.sim
    if household_meals.serve_carried(sim.households, npc, minute):
        actor.last_meal_minute = minute
        actor.action = "eating"
        return True
    for fixture in plan.furniture:
        store = system._storage_by_space.get(plan.uid, {}).get(fixture.uid)
        if not store or store.profile_id != "core:pantry_cabinet" or not taverns.usable(store, plan):
            continue
        bread = "core:bread"
        if not store.items.get(bread) or stolen_goods.count(sim.state, bread, holder="container:" + store.uid):
            continue
        if not system._furniture_reachable(plan, actor, fixture, 1500):
            point = system.fixture_target(plan, fixture)
            if not point:
                continue
            if actor.action != "fetching lunch" or not actor.waypoints:
                actor.target_x, actor.target_y = point
                system._household_route(plan, actor, point)
            if not actor.waypoints:
                continue
            actor.action = "fetching lunch"
            system._walk_inside(npc, plan, actor)
            return True
        goods = SettlementPhysicalGoodsSystem(system.state, sim.registry)
        row = goods.withdraw(npc, store, minute, items={bread: 2}, source_kind="staff_meal")
        if row:
            taverns.restock(sim, system.state.settlements[npc.settlement_id], store, bread,
                            row.items[bread], npc.uid)
            household_meals.serve_carried(sim.households, npc, minute)
            actor.last_meal_minute = minute
            actor.action = "eating"
            return True
    return False
