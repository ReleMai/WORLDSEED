"""A sealed ocean order is divided into liftable parcels only while at a landing."""
from .cargo_state import Cargo, Cart, MAX_CARGO, MAX_CARTS, SIZES, loads, slots
from .cargo_rules import measure
from .regional_markets import HANDLING
from .water_freight import bulk

CART_COST = {"core:wood": 6, "core:iron_bloom": 1, "core:plant_cordage": 2}


def strength(npc):
    return max(1, min(20, 5 + npc.skills.get("hauling", 0) + ("strong" in npc.traits) * 2
                      - npc.pain // 20 - npc.rest // 35))


def free_units(ship):
    return sum(ship.goods.values()) - ship.handled


def cart_for(state, town, npc):
    return next((v for v in state.carts.values() if v.owner == town.uid and v.puller == npc.uid), None)


def hitch(state, town, npc, site):
    return hitch_at(state, town, npc, site.warehouse, 1)


def hitch_at(state, town, npc, bay, limit):
    """A yard may build a cart from stores. Cattle districts can hire a local ox team."""
    if any(v.puller == npc.uid for v in state.carts.values()):
        return None
    for v in state.carts.values():
        if (v.owner == town.uid and not v.puller and v.z == npc.z == 0
                and abs(npc.x-v.x)+abs(npc.y-v.y) <= 1 and not loads(state, v.uid)):
            v.puller = npc.uid
            return v
    if (len(state.carts) >= MAX_CARTS or sum(v.owner == town.uid for v in state.carts.values()) >= limit
            or abs(npc.x-bay.x)+abs(npc.y-bay.y) > 1
            or any(town.stocks.get(k, 0) < n for k, n in CART_COST.items())):
        return None
    for k, n in CART_COST.items():
        town.stocks[k] -= n
    uid = state.uid("cart")
    animal = "core:cow" if "core:cow" in town.livestock_species_ids else ""
    state.carts[uid] = cart = Cart(uid, npc.x, npc.y, 0, npc.uid, animal, town.uid)
    return cart


def follow(state, npc, task, x, y):
    if uid := task.get("cart_uid"):
        cart = state.carts.get(uid)
        if cart and cart.puller == npc.uid:
            cart.x, cart.y, cart.z = x, y, npc.z


def pick(economy, npc, ship, minute):
    state = economy.state
    if (free_units(ship) <= 0 or len(state.cargo) >= MAX_CARGO or loads(state, npc.uid)
            or len(ship.hauls) >= 2 and npc.uid not in ship.hauls):
        return None
    good = next(iter(ship.goods))
    item = economy.registry.items[good]
    kind = "barrel" if good in economy.foods or good.endswith(("_oil", "_ale", "_water")) else "crate"
    tare, payload, volume = SIZES[kind]
    # Standard twelve-slot parcels can be split further for a lighter worker.
    order = min(free_units(ship), max(1, 12 // bulk(economy.registry, good)))
    row = (strength(npc), tare, payload, volume, item.mass_g, item.volume_ml, order)
    qty, _ = economy.regional_calculation(HANDLING, [row])
    if not qty:
        return None
    uid = state.uid("cargo")
    state.cargo[uid] = parcel = Cargo(uid, kind, npc.uid, {good: qty}, ship.uid)
    ship.hauls.setdefault(npc.uid, []).append(uid)
    ship.goods[good] -= qty
    if not ship.goods[good]:
        del ship.goods[good]
    economy.freight._move(parcel.items, ship.uid, uid, minute)
    return parcel


def speed(economy, npc, parcel):
    mass, _ = measure(economy.registry, parcel)
    _, percent = economy.regional_calculation(HANDLING, [(strength(npc), mass, 0, 0, 1, 1, 0)])
    return percent


def deposit(economy, ship, carrier, uid, minute):
    parcel = economy.state.cargo[uid]
    item, qty = next(iter(parcel.items.items()))
    ship.goods[item] = ship.goods.get(item, 0) + qty
    ship.handled += qty
    economy.freight._move(parcel.items, uid, ship.uid, minute)
    del economy.state.cargo[uid]
    ship.hauls[carrier].remove(uid)
    if not ship.hauls[carrier]:
        del ship.hauls[carrier]


def release(state, ship, porter):
    """End the dedicated task chain only. Other employment and visits survive."""
    if cart := cart_for(state, state.settlements[port(ship)], porter):
        cart.puller = ""
    porter.tasks[:] = [t for t in porter.tasks if t.get("dock_ship") != ship.uid]


def port(ship):
    return ship.destination if ship.handling == "unload" else ship.port


def fold(economy, ship, minute):
    """Reconcile the in-progress physical chain once on transition to distant work."""
    state = economy.state
    for carrier, ids in list(ship.hauls.items()):
        for uid in tuple(ids):
            deposit(economy, ship, carrier, uid, minute)
        release(state, ship, state.npcs[carrier])
