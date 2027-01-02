"""Walking parties derived from active local itineraries, never duplicate rosters."""
from collections import defaultdict

from . import party
from .artifacts import transfer_inventory_metadata
from .physical_goods import SettlementPhysicalGoodsSystem


def route(npc):
    if npc.age < 18 or not npc.tasks or not npc.alive or npc.hp <= 0:
        return None
    task = npc.tasks[0]
    if (task.get("kind") != "move" or task.get("exact") or not npc.settlement_id
            or "x" not in task or "y" not in task
            or any(t.get("shipment_uid") or t.get("delivery_uid") or t.get("storage_task")
                   or t.get("commerce_task") or t.get("reservation_uid") for t in npc.tasks)):
        return None
    intent = npc.tasks[1].get("action") if len(npc.tasks)>1 else ""
    if intent in ("steal","heal","answer_door","guard","territory_guard"):
        return None
    return npc.settlement_id, npc.z, task["x"], task["y"], intent


def parties(actors, state, minute, victim=''):
    groups = defaultdict(list)
    for npc in actors:
        if npc.uid in state.interior_actors or (npc.uid != victim and party.reserved(state,npc.uid,minute)):
            continue
        key = route(npc)
        if key:
            groups[key].append(npc)
    for key, bucket in groups.items():
        if len(bucket) < 2:
            continue
        rows = sorted(bucket,key=lambda n:n.uid)
        for i in range(0,len(rows),party.MAX_MEMBERS):
            members = rows[i:i+party.MAX_MEMBERS]
            if len(members)>1:
                yield key,members


def coordinate(sim, actors, minute):
    """Allow a short regroup at most twice per six game minutes. Keep original paths."""
    hold = set()
    for (_,_,x,y,_), members in parties(actors,sim.state,minute):
        ordered = sorted(members,key=lambda n:abs(x-n.x)+abs(y-n.y))
        front = ordered[0]
        for other in ordered[1:]:
            if 3 <= party._distance(front,other) <= 7 and minute%6 < 2:
                hold.add(front.uid)
                break
        for guest in members:
            if guest.hunger < 65 or guest.inventory.get("core:bread",0):
                continue
            for donor in members:
                if (donor.hunger < 45 and donor.inventory.get("core:bread",0)>1
                        and party._distance(donor,guest) <= 1):
                    goods = SettlementPhysicalGoodsSystem(sim.state, sim.registry)
                    if goods.add_to_actor(guest,"core:bread",1):
                        donor.inventory["core:bread"] -= 1
                        transfer_inventory_metadata(sim.state,sim.registry,{"core:bread":1},
                                                    donor.uid,guest.uid,minute,"Shared on the road")
                    break
    return hold


def escort(sim, victim):
    if not route(victim):
        return set()
    actors = sim.npcs.tick_managed_npcs(sim.player_pos)
    # An assault may already have made the victim the tactical opponent.
    for _,members in parties(actors,sim.state,sim.clock.minute,victim.uid):
        if any(n.uid == victim.uid for n in members):
            return {n.uid for n in members if n.uid != victim.uid}
    return set()
