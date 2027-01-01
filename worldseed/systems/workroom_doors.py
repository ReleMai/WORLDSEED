"""Room thresholds come from the actual jambs, never a nominal room corner."""
from .trade_interiors import doorway, programs


def stock(sim,plan):
    if plan.function != "market" or plan.floor_index:
        return None
    return getattr(sim.interiors, "_storage_by_space", {}).get(plan.uid, {}).get(plan.uid+":furnishing:market_stock")


def blocked(sim,plan,room):
    store = stock(sim,plan) if room.name=="Stock room" else None
    return bool(store and sim.property_storage.blocks_actor(store,"player"))


def crossing(sim,plan,old,actor):
    """Leaving is always legal, including after a change of owner or shift."""
    return any(room.name=="Stock room" and room.rect.contains(actor.x,actor.y)
               and not room.rect.contains(*old) and blocked(sim,plan,room)
               for room in plan.rooms)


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
        if room.uid.endswith((":hall",":gallery")) or ":wing:" in room.uid:
            continue
        aperture = doorway(plan,room)
        if aperture:
            a,b,c,d = aperture
            if admitted((a+c)//2,(b+d)//2):
                gates.append((room.uid,aperture,blocked(sim,plan,room)))
    return tuple(gates)
