"""Room thresholds come from the actual jambs, never a nominal room corner."""
from .trade_interiors import doorway, programs


def stock(sim,plan):
    if plan.function != "market" or plan.floor_index:
        return None
    return getattr(sim.interiors, "_storage_by_space", {}).get(plan.uid, {}).get(plan.uid+":furnishing:market_stock")


def guest_room(plan,room):
    return (plan.function == "inn" and plan.floor_index and
            room.name.startswith("Guest bedroom") and
            not any(room.rect.contains(s.x,s.y) for s in plan.stairs))


def blocked(sim,plan,room,uid="player"):
    if guest_room(plan,room):
        from .taverns import occupants
        if uid == plan.owner_uid:
            return False
        if uid != "player":
            npc = sim.state.npcs.get(uid)
            if npc and (npc.workplace_id == plan.building_id or
                        any(f.uid == npc.bed_fixture_id and room.rect.contains(f.x,f.y)
                            for f in plan.furniture)):
                return False
        return not any(who == uid and stay["space"] == plan.uid and stay["room"] == room.uid
                       for who,stay in occupants(sim.state,plan.building_id,sim.clock.minute))
    store = stock(sim,plan) if room.name=="Stock room" else None
    return bool(store and sim.property_storage.blocks_actor(store,uid))


def crossing(sim,plan,old,actor,uid="player"):
    """Leaving is always legal, including after a change of owner or shift."""
    return any((room.name=="Stock room" or guest_room(plan,room))
               and room.rect.contains(actor.x,actor.y)
               and not room.rect.contains(*old) and blocked(sim,plan,room,uid)
               for room in plan.rooms)


def opened(sim, room):
    return getattr(sim.interiors, "door_open_until", {}).get(room.uid, -1) >= sim.clock.minute


def approach(system, plan, actor, old, uid):
    """Swing a permitted door while walking up to it. Never open from hover."""
    if not plan.rooms or (plan.function not in programs() and plan.function!="residence"):
        return
    for room in plan.rooms:
        if room.uid.endswith((":hall",":gallery")) or ":wing:" in room.uid:
            continue
        r = room.rect
        if not (r.x-650 <= actor.x <= r.x+r.w+650 and r.y-650 <= actor.y <= r.y+r.h+650):
            continue
        aperture = doorway(plan, room)
        if not aperture:
            continue
        a,b,c,d = aperture
        if (a-310 <= actor.x <= c+310 and b-310 <= actor.y <= d+310
                and (r.contains(*old) or not blocked(system.sim,plan,room,uid))):
            system._swing(room.uid)


def sight_plan(sim,plan):
    """Add closed door leaves to a detached LOS view, never to navigation."""
    from copy import copy
    from .interior_state import InteriorRect
    if plan.function in ("prison","stockade"):
        return plan  # Iron bars admit sight.
    leaves = []
    for uid,(a,b,c,d),locked in visible(sim,plan,lambda x,y: True):
        if not locked and getattr(getattr(sim,"interiors",None),"door_open_until",{}).get(uid,-1)>=sim.clock.minute:
            continue
        if c-a>d-b:
            leaves.append(InteriorRect(a,(b+d)//2-1,c-a,2))
        else:
            leaves.append(InteriorRect((a+c)//2-1,b,2,d-b))
    if not leaves:
        return plan
    view = copy(plan)
    view.walls = [*plan.walls,*leaves]
    return view


def gate_reach(sim,plan,store,reach=1800):
    from .interiors import segment_clear
    if store is None or not store.locked:
        return False
    room = next((r for r in plan.rooms if r.name=="Stock room"),None)
    aperture = room and doorway(plan,room)
    actor = sim.interiors.player_presence()
    if not actor or not aperture:
        return False
    left, top, right, bottom = aperture
    x,y = (left+right)//2,(top+bottom)//2
    return ((actor.x-x)**2+(actor.y-y)**2 <= reach**2 and
            segment_clear(plan,(actor.x,actor.y),(x,y),radius=1))


def visible(sim,plan,admitted):
    if plan.function not in programs() and plan.function != "residence":
        return ()
    gates = []
    for room in plan.rooms:
        if not getattr(room,"uid","") or room.uid.endswith((":hall",":gallery")) or ":wing:" in room.uid:
            continue
        aperture = doorway(plan,room)
        if aperture:
            a,b,c,d = aperture
            if admitted((a+c)//2,(b+d)//2):
                gates.append((room.uid,aperture,blocked(sim,plan,room)))
    return tuple(gates)
