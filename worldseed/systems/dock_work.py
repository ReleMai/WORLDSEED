"""Physical sailing crew and harbor labor at materialized shipyards.

Dispatch reserves the same order and payment as distant shipping. Local ships
cannot sail or settle until the yard, boarding and porter tasks are complete.
"""
from worldseed.core.rng import PCG32, derive_seed
from . import dock_haul as haul
from . import ship_crews
from .cargo_state import loads, slots
from .household_economy import record_work_trade
from .names import person_name
from .fleet_state import DECK_ROLES


def site_at(economy, town_uid):
    ai = getattr(economy, "harbor_ai", None)
    physical = getattr(ai, "settlement_physicalization", None)
    if not physical:
        return None
    skeleton = physical.skeleton_for(town_uid)
    if skeleton:
        from .harbor_district import harbor_site
        return harbor_site(skeleton)


def roster(economy, town_uid, site):
    # Use the active exterior locator for local staff. Interior workers remain
    # indexed at their doorway and can take a duty after leaving the building.
    ai = economy.harbor_ai
    town = economy.state.settlements[town_uid]
    return tuple(n for n in ai.nearby_npcs(site.warehouse, 240)
                 if n.settlement_id == town.uid and n.age >= 16 and n.hp > 0
                 and n.workplace_id in (site.dock.uid, site.shipyard.uid)
                 and n.occupation in {"dock_porter", "sailor", "carpenter"}
                 and not n.migration_uid and not n.employment)


def muster(economy, ship, count, captain=""):
    """Name only the reserved labor slots. No extra NPCs, households or passenger stock."""
    if not ship.pilot:
        # One reserved distant sailor slot has a stable identity, like a wagon
        # captain. At home an actual named sailor can take that same slot.
        ship.pilot = person_name(PCG32(derive_seed(economy.seed, "merchant-pilot", ship.uid)))
    crew = {}
    used = {ship.pilot, captain}
    for role in DECK_ROLES[:count]:
        rng = PCG32(derive_seed(economy.seed, "merchant-crew", ship.uid, role))
        name = ship.crew.get(role)
        for _ in range(8):
            if name and name not in used:
                break
            name = person_name(rng)
        if name in used:
            name = f"{name} {role.title()}"
        crew[role] = name
        used.add(name)
    ship.crew = crew


def begin(economy, ship, phase):
    if not ship.pilot:
        muster(economy, ship, len(ship.crew))
    if not ship.goods:
        return False
    uid = ship.port if phase == "load" else ship.destination
    site = site_at(economy, uid)
    if not site or not any(n.occupation == "dock_porter" for n in roster(economy, uid, site)):
        ship.yard_minutes = 0
        return False
    ship.handling = phase
    ship.handled = 0
    return True


def ready(economy, ship, minute):
    """Only the hourly transport boundary releases an order."""
    uid = haul.port(ship)
    site = site_at(economy, uid)
    if (ship.enlisted and ship.handling == "load" and uid == ship.home
            and not ship_crews.ready(economy,ship,site,minute)):
        return False
    if site:
        if ship.yard_minutes or ship.hauls or haul.free_units(ship):
            return False
        if (not ship.enlisted and ship.handling == "load" and ship.home == uid and not ship.captain
                and any(n.occupation == "sailor" for n in roster(economy, uid, site))):
            return False
    else:
        # A region crossing the local LOD boundary reverts to aggregate crews.
        haul.fold(economy, ship, minute)
    ship.handling = ""
    ship.handled = ship.yard_minutes = 0
    return True


def aboard(state, npc):
    if npc.tasks and npc.tasks[0].get("kind") == "aboard":
        ship = state.merchant_ships.get(npc.tasks[0].get("dock_ship"))
        return bool(ship and (ship.captain == npc.uid or npc.uid in ship.enlisted.values()))
    return False


def pay(economy, town, npc, minute, amount=1):
    if town.wealth >= amount:
        town.wealth -= amount
        npc.wealth += amount
        record_work_trade(economy.state, npc, minute, "market_wage", amount, {})
    npc.skills["hauling"] = min(10, npc.skills.get("hauling", 0) + 1)


def landed(economy, ship, town, minute):
    if ship.enlisted:
        return ship_crews.landed(economy, ship, town, minute)
    captain = economy.state.npcs.get(ship.captain)
    if not captain:
        return
    if captain.alive:
        pay(economy, town, captain, minute, 2)
    if town.uid == ship.home or not captain.alive:
        # The sailor stood at this same pier before embarkation. The home
        # doorway, exterior position and carried inventory stay intact.
        captain.tasks[:] = [t for t in captain.tasks if t.get("dock_ship") != ship.uid]
        ship.captain = ""
        if ai := getattr(economy, "harbor_ai", None):
            ai._index_npc(captain)


def _step(ship, action, pos, **values):
    return dict(kind="perform", action=action, dock_ship=ship.uid, dock_phase=ship.handling,
                x=pos.x, y=pos.y, z=0, **values)


def _walk(ship, pos, action, *, cart=None, speed=100):
    return [dict(kind="move", x=pos.x, y=pos.y, z=0, physical_path=True, dock_ship=ship.uid,
                 dock_phase=ship.handling, cart_uid=cart.uid if cart else "", haul_speed=speed),
            _step(ship, action, pos)]


def _delivery(economy, ship, npc, site):
    target = site.pier if ship.handling == "load" else site.warehouse
    cart = haul.cart_for(economy.state, economy.state.settlements[haul.port(ship)], npc)
    if cart:
        steps = _walk(ship, target, "dock_unstrap", cart=cart)
        steps[0].update(haul.tow(economy.state, cart, economy.registry))
        return steps
    parcel = economy.state.cargo[ship.hauls[npc.uid][0]]
    return _walk(ship, target, "dock_store", speed=haul.speed(economy, npc, parcel))


def plan(ai, npc, town):
    if npc.occupation not in {"sailor", "dock_porter", "carpenter"} or not ai.state.merchant_ships:
        return None
    site = site_at(ai.economy, town.uid)
    if not site or npc.workplace_id not in (site.shipyard.uid, site.dock.uid):
        return None
    for ship in sorted(ai.state.merchant_ships.values(), key=lambda v: v.uid):
        if not ship.handling or haul.port(ship) != town.uid:
            continue
        if npc.uid in ship.hauls:
            return _delivery(ai.economy, ship, npc, site)
        if npc.occupation == "sailor":
            if ship.enlisted and npc.uid not in ship.enlisted.values():
                continue
            if ship.home == town.uid and not ship.captain and ship.handling == "load":
                return _walk(ship, site.pier, "dock_signon")
            continue
        if ship.yard_minutes and (npc.occupation == "dock_porter" or not npc.assigned_process_id):
            return _walk(ship, site.warehouse, "dock_caulk")
        if npc.occupation == "dock_porter" and haul.free_units(ship) and len(ship.hauls) < 2:
            source = site.warehouse if ship.handling == "load" else site.pier
            return _walk(ship, source, "dock_lift")
    return None


def perform(ai, npc, town, task, minute):
    """Validate at the actual action site. Stale tasks never complete a transfer."""
    state, economy = ai.state, ai.economy
    ship = state.merchant_ships.get(task.get("dock_ship"))
    if (not ship or not ship.handling or task.get("dock_phase") != ship.handling
            or town.uid != haul.port(ship) or npc.z != 0 or npc.uid in state.interior_actors):
        return
    site = site_at(economy, town.uid)
    if not site or npc.workplace_id not in (site.dock.uid, site.shipyard.uid):
        return
    source, target = site.warehouse, site.pier
    if ship.handling == "unload":
        source, target = target, source
    action = task["action"]
    pos = {"dock_caulk": site.warehouse, "dock_signon": site.pier, "dock_lift": source,
           "dock_stow": source, "dock_unstrap": target, "dock_store": target}[action]
    if abs(npc.x-pos.x)+abs(npc.y-pos.y) > 1:
        return
    if action == "dock_signon":
        if ship.enlisted:
            for role,uid in ship.enlisted.items():
                if uid == npc.uid and ship.home == town.uid and ship.handling == "load":
                    ship_crews.board(economy,ship,npc,role,minute)
            return
        if (not ship.captain and ship.home == town.uid and ship.handling == "load"
                and npc.occupation == "sailor"):
            ship.captain = npc.uid
            if npc.name in ship.crew.values():
                muster(economy, ship, len(ship.crew), npc.name)
            npc.tasks = [dict(kind="aboard", dock_ship=ship.uid)]
            npc.routine_phase = "at_sea"
            ai._index_npc(npc)
        return
    if action == "dock_caulk":
        if ship.yard_minutes > 0:
            ship.yard_minutes -= 20
            pay(economy, town, npc, minute)
        return
    if npc.occupation != "dock_porter":
        return
    cart = haul.cart_for(state, town, npc)
    if action == "dock_lift":
        if not haul.pick(economy, npc, ship, minute):
            if npc.uid in ship.hauls:
                npc.tasks[:0] = _delivery(economy, ship, npc, site)
            return
        if not cart:
            cart = haul.hitch(state, town, npc, site)
        if cart:
            npc.tasks.insert(0, _step(ship, "dock_stow", source))
        else:
            npc.tasks[:0] = _delivery(economy, ship, npc, site)
        return
    if npc.uid not in ship.hauls:
        return
    held = next((state.cargo[uid] for uid in ship.hauls[npc.uid]
                 if state.cargo[uid].holder == npc.uid), None)
    if action == "dock_stow" and held and cart and len(loads(state, cart.uid)) < slots(cart):
        held.holder = cart.uid
        if haul.free_units(ship) and len(loads(state, cart.uid)) < slots(cart):
            npc.tasks.insert(0, _step(ship, "dock_lift", source))
        else:
            npc.tasks[:0] = _delivery(economy, ship, npc, site)
    elif action == "dock_unstrap" and not held and cart:
        parcel = state.cargo[ship.hauls[npc.uid][0]]
        if parcel.holder == cart.uid and haul.speed(economy, npc, parcel):
            parcel.holder = npc.uid
            npc.tasks.insert(0, _step(ship, "dock_store", target))
    elif action == "dock_store" and held:
        haul.deposit(economy, ship, npc.uid, held.uid, minute)
        pay(economy, town, npc, minute)
        if npc.uid in ship.hauls:
            npc.tasks.insert(0, _step(ship, "dock_unstrap", target))
        else:
            haul.release(state, ship, npc)
