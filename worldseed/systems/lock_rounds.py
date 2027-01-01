"""A closing round exists only while an occupied or prepared local shop is active."""
from dataclasses import dataclass

from worldseed.core.coords import WorldPos


@dataclass
class Round:
    door: object
    closing: bool
    assigned: int
    checked: bool = False
    warned: bool = False


def _occupants(sim, building):
    # The physical plan pins all floors to a single building id.
    ground = sim.state.interiors.get("interior:"+building)
    if not ground:
        return
    for index in range(ground.floor_count):
        plan = ground if index==0 else sim.state.interiors.get(ground.uid+":floor:"+str(index))
        if plan and plan.building_id==building:
            for uid,actor in sim.interiors.actors_in_space(plan.uid):
                yield uid,actor,plan


def schedule(security,door,closing,minute):
    """Reserve one suitable employee per building. Never refresh a picked lock."""
    sim = getattr(security,"sim",None)
    if not sim or "interior:"+door.property_id not in sim.state.interiors:
        return False
    workers = security.rounds
    # One sweep checks all entrances. Do not assign a second owner to the back door.
    current = next((uid for uid,job in workers.items() if job.door.property_id==door.property_id),None)
    if current:
        if workers[current].closing == closing and minute-workers[current].assigned < 120:
            return True
        del workers[current]
    if closing == door.locked or (not closing and not door.schedule_locked):
        return False
    occupants = {uid for uid,_,_ in _occupants(sim,door.property_id)}
    candidates = set(occupants)
    candidates.update(n.uid for n in sim.npcs.nearby_npcs(WorldPos(door.x,door.y,door.z),38))
    candidates.update(door.keyholder_uids)
    candidates.add(door.owner_uid)
    available = []
    for uid in candidates:
        n = sim.state.npcs.get(uid)
        if (not n or not n.alive or n.hp < 30 or n.migration_uid or uid in workers
                or n.z!=door.z or n.settlement_id!=door.settlement_id or uid in sim.state.player_party
                or uid in sim.state.interior_actors and uid not in occupants
                or n.uid!=door.owner_uid and n.workplace_id!=door.property_id and uid not in door.keyholder_uids
                or any(t.get("reservation_uid") or t.get("storage_task") or t.get("commerce_task") for t in n.tasks)):
            continue
        distance = abs(n.x-door.x)+abs(n.y-door.y)
        if distance<=40 or uid in occupants:
            available.append((uid!=door.owner_uid,uid not in occupants,distance,uid))
    if available:
        workers[min(available)[-1]]=Round(door,closing,minute)
        return True
    # An unattended building with a visitor must remain open until a real
    # employee is available. Unstaffed empty lots keep the aggregate schedule.
    return closing and bool(occupants)


def _finish(sim,job):
    """A schedule can operate only healthy locks, never a manual override."""
    for d in sim.property_security.doors_for_property(job.door.property_id):
        if d.role!="entrance" or d.picked or d.forced:
            continue
        if job.closing and not d.locked:
            d.locked=d.schedule_locked=True
        elif not job.closing and d.schedule_locked:
            d.locked=d.schedule_locked=False


def outside(sim,n,minute):
    from . import party
    security=sim.property_security
    job=security.rounds.get(n.uid)
    if not job:
        return False
    door=job.door
    if (minute-job.assigned>120 or door.picked or door.forced
            or not security.authorized_actor(door,n.uid)):
        security.rounds.pop(n.uid,None)
        return False
    dest=WorldPos(door.x,door.y,door.z)
    if abs(n.x-door.x)+abs(n.y-door.y)>1:
        if not party.advance(sim,n,dest):
            return False
        return True
    if job.closing:
        occupied = any(_occupants(sim,door.property_id))
        if not job.checked or occupied:
            system=sim.interiors
            plan=sim.state.interiors.get("interior:"+door.property_id)
            if not plan:
                return False
            if n.workplace_id==door.property_id:
                return system.enter_work_npc(n,door.uid)
            point=system._npc_entry_point(plan,door.uid)
            if not point:
                return False
            from .interior_state import InteriorActor
            from .interiors import align_actor
            actor=InteriorActor(plan.uid,*point,action="working",last_tick=minute)
            system._put_actor(n.uid,actor)
            align_actor(sim,plan,n.uid,actor)
            system._refresh_npc_index(n.uid)
            return True
    _finish(sim,job)
    security.rounds.pop(n.uid,None)
    return True


def clear_threshold(sim,landing,threshold):
    """Leave the last worker a clear exit where the apron has room."""
    _,_,dx,dy=threshold
    for ox,oy in ((dx,dy),(-dy,dx),(dy,-dx)):
        p=landing.moved(ox,oy)
        if (not sim.settlement_physicalization.shell_at(p)
                and sim._prepared_shell_landing(p) and sim.environment.fluid_passable(p)
                and not sim.property_security.door_at(p)
                and not any(n.alive and n.uid not in sim.state.interior_actors
                            for n in sim.npcs.nearby_npcs(p,0))):
            return p
    return landing


def _escort(system,plan,actor):
    from .interiors import interior_path,align_actor,move_actor
    if plan.floor_index:
        stair=next((s for s in plan.stairs if s.direction=="down"),None)
        if not stair:
            return
        goal=stair.x+stair.w//2,stair.y+stair.h-300
    else:
        _,goal=system._nearest_exit(plan,actor)
    if abs(actor.x-goal[0])+abs(actor.y-goal[1])<400:
        if plan.floor_index:
            system._transfer_stairs("player",actor,stair)
        else:
            system.exit(escort=True)
        return
    path=interior_path(plan,(actor.x,actor.y),goal,walking=True)
    if not path:
        return
    x,y=path[0]
    dx,dy=x-actor.x,y-actor.y
    length=max(1,abs(dx)+abs(dy))
    if move_actor(plan,actor,dx*min(length,850)//length,dy*min(length,850)//length):
        align_actor(system.sim,plan,"player",actor)
        system.remember_player_sight()


def inside(system,n,actor,plan,minute):
    """Visit a room, escort uninvited visitors to the actual exit and recheck."""
    security=system.sim.property_security
    job=security.rounds[n.uid]
    door=job.door
    if (door.property_id!=plan.building_id or minute-job.assigned>120 or door.picked or door.forced):
        del security.rounds[n.uid]
        return False
    others=[row for row in _occupants(system.sim,plan.building_id) if row[0]!=n.uid]
    visitor=next((row for row in others if not security.authorized_actor(door,row[0])),None)
    if not job.closing or job.checked and not visitor:
        if not system._household_floor_step(n,actor,plan,0):
            system._workplace_tick(n,actor,plan,minute,leaving=True)
            if n.uid not in system.state.interior_actors and others:
                # Other authorized staff finish at their own cadence. The
                # last person out can check again on the next hour.
                del security.rounds[n.uid]
        return True
    if visitor:
        uid,target,floor=visitor
        if system._household_floor_step(n,actor,plan,floor.floor_index):
            return True
        goal=target.x,target.y
        from .interiors import segment_clear
        if abs(actor.x-target.x)+abs(actor.y-target.y)<=2000 and segment_clear(plan,(actor.x,actor.y),goal):
            # Reaching the visitor already supplied the inspection waypoint.
            # Still check all floors for additional visitors before turning the key.
            job.checked=True
            if uid=="player":
                if not job.warned:
                    system.sim._message("Closing time. A staff member escorts you to the door.")
                    job.warned=True
                _escort(system,plan,target)
            else:
                guest=system.state.npcs.get(uid)
                if guest and not system._household_floor_step(guest,target,plan,0):
                    system._workplace_tick(guest,target,plan,minute,leaving=True)
            return True
    else:
        # A representative waypoint across the room, then a final occupancy
        # check at the threshold. A new entrant invalidates the clearance.
        if actor.action=="checking rooms" and not actor.waypoints:
            job.checked=True
            return True
        goal=next((point for f in reversed(plan.furniture)
                   if (point:=system.fixture_target(plan,f))), (plan.entry_x,plan.entry_y))
    if (actor.target_x,actor.target_y)!=goal or not actor.waypoints:
        actor.target_x,actor.target_y=goal
        system._household_route(plan,actor,goal)
    actor.action="checking rooms"
    system._walk_inside(n,plan,actor)
    return True
