"""Evening plans use the normal street, queue, room and stair movement paths."""
from worldseed.core.rng import hash_u64
from . import npc_portals, npc_visits
from .npc_schedule import schedule_at

MAX_GUESTS = 8


def open_tables(ai, minute):
    """Index staffed common rooms once per decision boundary. Never create a plan."""
    state = ai.state
    leases = getattr(state, "tavern_guests", {})
    for uid, stay in tuple(leases.items()):
        if stay["until"] <= minute or uid not in state.npcs or not state.npcs[uid].alive:
            del leases[uid]
    result = {}
    if (not 900 <= minute % 1440 <= 1200 or not ai.interiors or not ai.property_security
            or getattr(ai.world, "settlement_plan_version", 0) < 14):
        return result
    for uid, actor in state.interior_actors.items():
        keeper = state.npcs.get(uid)
        if not keeper or keeper.occupation != "innkeeper":
            continue
        plan = state.interiors.get(actor.space_id)
        if not serving(keeper, plan, ai.seed, minute):
            continue
        seated = sum(1 for who, _ in ai.interiors.actors_in_space(plan.uid)
                     if (n := state.npcs.get(who)) and n.tasks and n.tasks[0].get("action") == "tavern")
        result.setdefault(keeper.settlement_id, {})[plan.uid] = MAX_GUESTS - seated
    return result


def serving(keeper, plan, seed, minute):
    return (plan and plan.function == "inn" and not plan.floor_index and keeper.alive
            and keeper.hp >= 30 and keeper.occupation == "innkeeper"
            and keeper.workplace_id == plan.building_id and schedule_at(keeper, seed, minute).is_work)


def invite(ai, npc, town, minute, places):
    """Offer a public evening out only during free time, after urgent and paid commitments."""
    if (not npc.alive or npc.age < 18 or npc.occupation == "innkeeper" or npc.z or npc.migration_uid
            or npc.uid in ai.state.tavern_guests
            or (npc.tasks and npc.tasks[0].get("schedule_goal") not in {"learn", "socialize", "rest", "worship"})
            or schedule_at(npc, ai.seed, minute).activity not in ("personal", "leisure")
            or ai._protected_plan(npc) or ai._urgent_goals(npc, town, minute)
            or hash_u64(ai.seed, "inn-evening", npc.uid, minute//60) % 100 >= 45 + npc.needs.get("social", 0)//3
            or any(m.get("type") == "tavern" and m["minute"]//1440 == minute//1440 for m in npc.memories)):
        return

    def distance(plan):
        return abs(npc.x - plan.exterior_x) + abs(npc.y - plan.exterior_y)

    sites = (ai.state.interiors[uid] for uid in places if places[uid] > 0)
    for plan in sorted(sites, key=lambda p: (distance(p), p.uid)):
        if distance(plan) > 128:
            break
        shell = ai.settlement_physicalization.shell_for_building(plan.building_id)
        entry = shell and npc_portals.choose(ai, npc, shell, minute)
        if not entry:
            continue
        _, door, point = entry
        timeout = minute + 60
        npc.tasks = [dict(kind="move", x=point.x, y=point.y, z=point.z, exact=True, physical_path=True,
                          interior_visit_door_uid=door, inn_evening=timeout),
                     dict(kind="perform", action="tavern", inn_evening=timeout)]
        npc.goal = "socialize"
        places[plan.uid] -= 1
        return


def _to_bed(system, npc, actor, plan, task, stay, minute):
    floor = system.state.interiors.get(stay["space"])
    if not floor or stay["building"] != plan.building_id:
        return False
    if system._household_floor_step(npc, actor, plan, floor.floor_index):
        return True
    bed = next((f for f in floor.furniture if f.uid == stay["bed"]), None)
    spot = bed and system.fixture_target(floor, bed)
    if not spot:
        return False
    if (actor.x, actor.y) == spot:
        actor.action = "sleeping in a rented room"
        if minute >= task.get("rest_at", 0):
            npc.rest = max(0, npc.rest - 12)
            task["rest_at"] = minute + 30
    else:
        if (actor.target_x, actor.target_y) != spot or not actor.waypoints:
            actor.target_x, actor.target_y = spot
            system._household_route(plan, actor, spot)
        if not actor.waypoints:
            return False
        actor.action = "going to bed"
        system._walk_inside(npc, plan, actor)
    return True


def visit(system, npc, actor, plan, town, minute):
    task = npc.tasks[0]
    closing = task.get("closing", task["inn_evening"])
    if not town or minute >= closing or npc.hp <= 50 or npc.hunger >= 85 or npc.thirst >= 85:
        stay = system.state.tavern_guests.get(npc.uid)
        if (stay and minute < stay["until"] - 240 and npc.hp > 50 and npc.hunger < 85 and npc.thirst < 85
                and _to_bed(system, npc, actor, plan, task, stay, minute)):
            return
        if not system._household_floor_step(npc, actor, plan, 0):
            system._workplace_tick(npc, actor, plan, minute, leaving=True)
            if npc.uid not in system.state.interior_actors:
                npc.tasks.pop(0)
        return
    if "next_round" in task:
        if task["next_round"] <= minute:
            from .tavern_rounds import play
            play(system, plan, town, minute)
        return
    if not actor.waypoints and (actor.x, actor.y) != (actor.target_x, actor.target_y):
        for point in npc_visits._places(system, plan, actor, "tavern"):
            system._household_route(plan, actor, point)
            if actor.waypoints or (actor.x, actor.y) == point:
                actor.target_x, actor.target_y = point
                break
        else:
            task["closing"] = minute
            return
    if actor.waypoints:
        actor.action = "joining a table"
        system._walk_inside(npc, plan, actor)
        return
    actor.action = "at the inn"
    task["next_round"] = (minute//30 + 1)*30
    task["closing"] = min(minute + 135, minute//1440*1440 + 1290)
    npc.memories.append(dict(type="tavern", minute=minute, subject=plan.building_id, salience=3, valence=2))
    del npc.memories[:-40]
