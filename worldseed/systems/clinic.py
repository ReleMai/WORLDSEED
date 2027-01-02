"""Bedside rounds by the existing clinic workforce, using carried supplies."""
from collections import Counter


def clinical_role(npc):
    if getattr(npc, "occupation", "") != "healer":
        return ""
    return getattr(npc, "backstory", {}).get("clinical_role", "doctor")


def staff_clinics(skeleton, residents, newcomers):
    """Fill vacancies without displacing an existing job or creating population."""
    clinics = sorted(s.uid for s in skeleton.structures if s.function == "clinic" and not s.destroyed)
    if not clinics:
        return
    adults = [n for n in (*residents, *newcomers) if n.alive and n.age >= 18]
    counts = Counter(n.occupation for n in adults)
    for site in clinics:
        crew = [n for n in adults if n.occupation == "healer" and n.workplace_id == site]
        for role in ("doctor", "nurse"):
            if any(clinical_role(n) == role for n in crew):
                continue
            candidates = [n for n in adults if not n.workplace_id and not n.employment
                          and not n.assigned_process_id and not n.tasks
                          and (n.occupation in ("healer", "unemployed")
                               or (n in newcomers and counts[n.occupation] > 1
                                   and n.occupation not in ("guard", "merchant", "innkeeper")))]
            if not candidates:
                break
            worker = min(candidates, key=lambda n: (n.occupation != "healer", n.occupation != "unemployed", n.uid))
            counts[worker.occupation] -= 1
            worker.occupation = "healer"
            worker.workplace_id = site
            worker.backstory["clinical_role"] = role
            counts["healer"] += 1
            crew.append(worker)


def rounds(system, worker, actor, plan, minute):
    """Walk to real supplies and a bedside while the service shift is active.

    A treatment is recorded on the patient's visit, never on a render frame.
    The worker returns to their station for normal reservation completion.
    """
    from .npc_visits import standing_points
    from .physical_goods import SettlementPhysicalGoodsSystem

    role = clinical_role(worker)
    staff = system.actors_in_space(plan.uid)
    visits = []
    for uid, visitor in staff:
        patient = system.state.npcs.get(uid)
        if not patient or patient is worker or not patient.alive or not patient.tasks:
            continue
        task = patient.tasks[0]
        if (visitor.action == "receiving care" and not visitor.waypoints and not task.get("attended_by")
                and task.get("action") == "heal" and task.get("visit_property") == plan.building_id
                and (patient.hp < 100 or patient.pain)):
            visits.append((patient, visitor, task))
    if not visits:
        return False
    patient, visitor, task = min(visits, key=lambda request: (request[0].hp, request[0].uid))
    if role == "doctor":
        tool, remedies = "core:surgeon_kit", ("core:fever_syrup", "core:herbal_tonic")
    else:
        tool, remedies = "core:nurse_bag", ("core:linen_compress", "core:balm_pot")
    medicine = next((item for item in remedies if worker.inventory.get(item)), "")
    needed = (tool,) if not worker.inventory.get(tool) else remedies if not medicine else ()
    if needed:
        storage = system._storage_by_space.get(plan.uid, {})
        for fixture in plan.furniture:
            store = storage.get(fixture.uid)
            if not store or store.owner == "player" or store.locked:
                continue
            iid = next((item for item in needed if store.items.get(item)), "")
            if not iid:
                continue
            if system._furniture_reachable(plan, actor, fixture, 850):
                goods = SettlementPhysicalGoodsSystem(system.state, system.sim.registry)
                return bool(goods.withdraw(worker, store, minute, items={iid: 1},
                                           source_kind="clinic", source_uid=plan.building_id))
            if _walk(system, worker, actor, plan, standing_points(fixture), staff):
                return True
        return False
    dx, dy = visitor.x - actor.x, visitor.y - actor.y
    from .illumination import segment_clear
    if max(abs(dx), abs(dy)) <= 1150 and segment_clear(plan, actor.x, actor.y, visitor.x, visitor.y):
        count = worker.inventory[medicine]
        if count == 1:
            del worker.inventory[medicine]
        else:
            worker.inventory[medicine] = count-1
        patient.hp = min(100, patient.hp + (32 if role == "doctor" else 24))
        patient.pain = max(0, patient.pain - (5 if role == "nurse" else 3))
        task["attended_by"] = worker.uid
        actor.action = "clinic_duty"
        actor.waypoints.clear()
        worker.facing_dx, worker.facing_dy = ((1 if dx>0 else -1, 0) if abs(dx)>abs(dy)
                                              else (0, 1 if dy>0 else -1))
        return True
    return _walk(system, worker, actor, plan, ((visitor.x+u, visitor.y+v)
                 for u,v in ((900,0),(-900,0),(0,900),(0,-900))), staff)


def _walk(system, worker, actor, plan, points, staff):
    from .npc_visits import free_spot
    from .interiors import position_clear
    for point in points:
        if not position_clear(plan, *point) or not free_spot((a for _,a in staff),actor,point,gap=650):
            continue
        if (actor.target_x, actor.target_y) != point or not actor.waypoints:
            system._household_route(plan, actor, point)
        if actor.waypoints:
            actor.target_x, actor.target_y = point
            actor.action = "clinic rounds"
            system._walk_inside(worker, plan, actor)
            return True
    return False
