"""Physical custody of existing market orders at active workplaces."""
from . import dock_haul, draft_teams
from .cargo_state import Cargo, MAX_CARGO, SIZES, loads, slots
from .regional_markets import HANDLING


def local(system, town_id):
    lookup = getattr(system.physicalization, "skeleton_for", None)
    skeleton = lookup and lookup(town_id)
    return getattr(getattr(skeleton, "plan", None), "version", 0) >= 21


def fit(system, npc, good, quantity):
    eco = system.economy
    item = eco.registry.items[good]
    kind = "barrel" if good in eco.foods else "crate"
    row = (dock_haul.strength(npc), *SIZES[kind], item.mass_g, item.volume_ml, quantity)
    return kind, eco.regional_calculation(HANDLING, [row])[0]


def near(actor, place):
    return actor.z == place.z and abs(actor.x-place.x) + abs(actor.y-place.y) <= 1


def pickup(system, order, storage, minute):
    state = system.state
    npc = state.npcs.get(order.carrier_uid)
    town = state.settlements.get(order.settlement_id)
    if not (npc and npc.alive and town and storage and (storage.interior_space_id or near(npc, storage))):
        return False
    if len(state.cargo) >= MAX_CARGO or loads(state, npc.uid):
        return False
    kind, qty = fit(system, npc, order.item_id, order.quantity)
    if qty < order.quantity or order.parcel_uid in state.cargo:
        return False
    travel = next((t for t in npc.tasks if t.get("shipment_uid") == order.uid
                   and t.get("to_market")), None)
    if travel is None:
        return False
    goods = {order.item_id: qty}
    box = Cargo(order.parcel_uid, kind, npc.uid, goods, order.uid)
    state.cargo[box.uid] = box
    # The order keeps a reference only. Grades follow the actual inventory.
    order.quantity = 0
    system.economy.freight._move(goods, order.uid, box.uid, minute)
    travel["haul_speed"] = dock_haul.speed(system.economy, npc, box)
    if storage.interior_space_id:
        return True
    cart = dock_haul.hitch_at(state, town, npc, storage, 3)
    if cart:
        travel.update(cart_uid=cart.uid, haul_speed=65)
        i = npc.tasks.index(travel)
        data = dict(kind="perform", shipment_uid=order.uid, cart_uid=cart.uid, commerce_task=True)
        npc.tasks.insert(i+1, dict(**data, action="workplace_unstrap"))
        npc.tasks.insert(i, dict(**data, action="workplace_stow"))
    return True


def transfer(system, npc, town, task):
    state = system.state
    cart = state.carts.get(task["cart_uid"])
    if not cart or cart.puller != npc.uid or cart.owner != town.uid:
        return
    if task["action"] == "workplace_park":
        draft_teams.park(state, cart)
        return
    order = state.workplace_shipments.get(task["shipment_uid"])
    if not order or order.carrier_uid != npc.uid or not near(npc, cart):
        return
    box = state.cargo.get(order.parcel_uid)
    if not box:
        return
    if task["action"] == "workplace_stow":
        if box.holder == npc.uid and len(loads(state, cart.uid)) < slots(cart):
            box.holder = cart.uid
            for walk in npc.tasks:
                if walk.get("cart_uid") == cart.uid and walk.get("to_market"):
                    walk.update(dock_haul.tow(state, cart, system.economy.registry))
                    break
    elif box.holder == cart.uid and not loads(state, npc.uid):
        qty = box.items[order.item_id]
        if fit(system, npc, order.item_id, qty)[1] == qty:
            box.holder = npc.uid


def at_market(system, order):
    npc = system.state.npcs.get(order.carrier_uid)
    town = system.state.settlements.get(order.settlement_id)
    box = system.state.cargo.get(order.parcel_uid)
    return (npc and npc.alive and town and box and box.holder == npc.uid
            and npc.uid not in system.state.interior_actors and near(npc, system._market_pos(town)))


def release(system, order, town, minute, distant):
    state = system.state
    npc = state.npcs.get(order.carrier_uid)
    box = state.cargo.get(order.parcel_uid)
    if box:
        order.quantity = box.items[order.item_id]
        system.economy.freight._move(box.items, box.uid, order.uid, minute)
        del state.cargo[box.uid]
    if not box or not npc or not (cart := dock_haul.cart_for(state, town, npc)):
        return
    source = next((c for c in state.containers.values() if c.uid == order.source_uid), None)
    if distant or not source or source.interior_space_id:
        draft_teams.park(state, cart)
        return
    npc.tasks[:0] = [
        dict(kind="move", x=source.x, y=source.y, z=source.z, physical_path=True,
             commerce_task=True, cart_uid=cart.uid),
        dict(kind="perform", action="workplace_park", cart_uid=cart.uid, commerce_task=True),
    ]


def recover(system, order, npc, minute):
    """Repair interrupted final walks without crediting a nearby market remotely."""
    if any(t.get("shipment_uid") == order.uid for t in npc.tasks):
        return
    state = system.state
    if order.status == "assigned":
        # The shipment still sits in the source's sealed pickup reservation.
        source = next((c for c in state.containers.values() if c.uid == order.source_uid), None)
        if source:
            source.items[order.item_id] = source.items.get(order.item_id, 0) + order.quantity
            system.economy.freight._move({order.item_id: order.quantity}, order.uid,
                                         "container:"+source.uid, minute)
            order.status = "cancelled"
        return
    town = state.settlements[order.settlement_id]
    place = system._market_pos(town)
    box = state.cargo[order.parcel_uid]
    cart = dock_haul.cart_for(state, town, npc)
    base = dict(shipment_uid=order.uid, commerce_task=True)
    move = dict(**base, kind="move", x=place.x, y=place.y, physical_path=True)
    steps = [move]
    if cart and box.holder == cart.uid:
        move.update(dock_haul.tow(state, cart, system.economy.registry))
        steps.append(dict(**base, kind="perform", action="workplace_unstrap", cart_uid=cart.uid))
    else:
        if cart:
            draft_teams.park(state, cart)
        move["haul_speed"] = dock_haul.speed(system.economy, npc, box)
    steps.append(dict(**base, kind="perform", action="workplace_dropoff"))
    npc.tasks[:0] = steps
