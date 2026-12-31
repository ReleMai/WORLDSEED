"""Persist a hull, its title and its one current freight contract across voyages."""
from dataclasses import dataclass, field

MAX_SHIPS = 128
MAX_HOME = 3
HOLD = 48
DECK_ROLES = ("mate", "boatswain")
POSTS = ("captain", *DECK_ROLES)


@dataclass(slots=True)
class MerchantShip:
    uid: str
    owner_uid: str
    home: str
    port: str  # Last port of call, including while travelling.
    condition: int = 100
    destination: str = ""
    lane: str = ""
    goods: dict[str, int] = field(default_factory=dict)
    escrow: int = 0
    commission: int = 0
    departed: int = 0
    checked: int = 0
    progress: int = 0
    required: int = 0
    held: bool = False
    deliveries: int = 0
    fees: int = 0
    # In a materialized harbor, the manifest follows each parcel through
    # the yard. The parcel's contents leave goods until that porter arrives.
    handling: str = ""
    handled: int = 0
    yard_minutes: int = 0
    captain: str = ""
    pilot: str = ""
    hauls: dict[str, list[str]] = field(default_factory=dict)
    crew: dict[str, str] = field(default_factory=dict)
    # Legacy pilot and deck names are used only by ships without bound NPCs.
    enlisted: dict[str, str] = field(default_factory=dict)
    wages: dict[str, int] = field(default_factory=dict)
    watch_minute: int = -1
    rescue_for: str = ""
    towing: bool = False
    rescues: int = 0
    helm_until: int = 0


def manifest(state, ship):
    cargo = dict(ship.goods)
    for ids in ship.hauls.values():
        for uid in ids:
            for item, qty in state.cargo[uid].items.items():
                cargo[item] = cargo.get(item, 0) + qty
    return cargo


def _staged(ship, raw, people, sealed):
    if (ship.handling not in ("", "load", "unload")
            or not isinstance(ship.pilot, str) or len(ship.pilot) > 128
            or not isinstance(ship.captain, str)
            or not isinstance(ship.hauls, dict) or len(ship.hauls) > 2
            or ship.yard_minutes not in (0, 20, 40, 60)
            or ship.captain and ship.captain not in people):
        return None
    if (not isinstance(ship.crew, dict) or len(ship.crew) > len(DECK_ROLES)
            or set(ship.crew) != set(DECK_ROLES[:len(ship.crew)])
            or any(not isinstance(name, str) or not name.strip() or len(name) > 128
                   or not name.isprintable() for name in ship.crew.values())
            or len(set(ship.crew.values())) != len(ship.crew)
            or ship.pilot in ship.crew.values()):
        return None
    if not ship.handling and (ship.hauls or ship.handled or ship.yard_minutes):
        return None
    if ship.handling and (not ship.destination or ship.yard_minutes and ship.handling != "load"):
        return None
    cargo = dict(ship.goods)
    rows, carts = raw.get("cargo", {}), raw.get("carts", {})
    if not isinstance(rows, dict) or not isinstance(carts, dict):
        return None
    for porter, ids in ship.hauls.items():
        if (not isinstance(porter, str) or porter not in people or not isinstance(ids, list)
                or not 1 <= len(ids) <= 6):
            return None
        for uid in ids:
            if not isinstance(uid, str) or uid in sealed:
                return None
            sealed.add(uid)
            row = rows.get(uid)
            if not isinstance(row, dict) or row.get("owner") != ship.uid:
                return None
            holder = row.get("holder")
            if not isinstance(holder, str):
                return None
            cart = carts.get(holder)
            if holder != porter and not (isinstance(cart, dict) and cart.get("puller") == porter):
                return None
            goods = row.get("items")
            if not isinstance(goods, dict) or len(goods) != 1:
                return None
            for item, qty in goods.items():
                if (type(qty) is not int or qty < 1 or type(cargo.get(item, 0)) is not int):
                    return None
                cargo[item] = cargo.get(item, 0) + qty
    if (len(cargo) > 1 or any(type(q) is not int for q in ship.goods.values())
            or ship.handled > sum(ship.goods.values()) or ship.handling and not cargo and not ship.rescue_for):
        return None
    return cargo


def _valid_roll(ship, raw, people, reserved):
    if (not isinstance(ship.enlisted, dict) or not isinstance(ship.wages, dict)
            or type(ship.watch_minute) is not int or ship.watch_minute < -1
            or len(ship.enlisted) > len(POSTS) or len(ship.wages) > len(POSTS)
            or any(role not in POSTS or not isinstance(uid,str) or uid not in people
                   for role,uid in ship.enlisted.items())
            or len(set(ship.enlisted.values())) != len(ship.enlisted)
            or any(uid not in ship.enlisted.values() or type(amount) is not int
                   or not 0 < amount <= 1000000 for uid,amount in ship.wages.items())):
        return False
    if not ship.enlisted:
        if ship.captain:
            if ship.captain in reserved:
                return False
            reserved.add(ship.captain)
        return True
    if not isinstance(ship.crew,dict) or set(ship.enlisted) != {"captain", *ship.crew}:
        return False
    if ship.captain and ship.enlisted.get("captain") != ship.captain:
        return False
    away = ship.destination or ship.home != ship.port
    for role,uid in ship.enlisted.items():
        npc = people[uid]
        if not isinstance(npc,dict):
            return False
        if not away:
            continue
        if uid in reserved:
            return False
        reserved.add(uid)
        if not npc.get("alive", True):
            continue
        homes = raw.get("households",{})
        family = npc.get("family_uid")
        home = homes.get(family) if isinstance(homes,dict) and isinstance(family,str) else None
        if (not isinstance(home,dict) or not isinstance(home.get("member_uids"),list)
                or uid not in home["member_uids"] or npc.get("settlement_id") != ship.home):
            return False
        tasks = npc.get("tasks")
        if (not isinstance(tasks,list) or not tasks or not isinstance(tasks[0],dict)
                or tasks[0].get("dock_ship") != ship.uid
                or (tasks[0].get("kind") != "aboard" and ship.handling != "load")):
            return False
        if tasks[0].get("kind") == "aboard":
            if tasks[0].get("post") != role or role == "captain" and ship.captain != uid:
                return False
    return True


def valid_fleet(raw):
    ships = raw.get("merchant_ships", {})
    if not isinstance(ships, dict) or len(ships) > MAX_SHIPS:
        return False
    towns, people = raw.get("settlements", {}), raw.get("npcs", {})
    plans = raw.get("interiors",{})
    if not isinstance(plans,dict):
        return False
    for uid, plan in plans.items():
        if not isinstance(plan,dict):
            return False
        hull = plan.get("building_id","")
        if plan.get("function") == "ship_deck" or str(hull).startswith("ship:"):
            if (not isinstance(hull,str) or hull not in ships or uid != "interior:"+hull
                    or plan.get("door_uid") != "gangway:"+hull or plan.get("function") != "ship_deck"
                    or plan.get("layout_id") != "core:ship_deck" or plan.get("floor_count") != 1):
                return False
    counts, sealed, officers, reserved = {}, set(), set(), set()
    distressed = set()
    for key, row in ships.items():
        if not isinstance(row, dict) or not isinstance(key, str) or not key.startswith("ship:"):
            return False
        try:
            ship = MerchantShip(**row)
        except TypeError:
            return False
        if (ship.uid != key or any(not isinstance(value, str) for value in
                (ship.owner_uid, ship.home, ship.port, ship.destination, ship.lane))
                or not isinstance(towns, dict) or not isinstance(people, dict)
                or ship.home not in towns or ship.port not in towns
                or (ship.owner_uid not in people and ship.owner_uid != ship.home)):
            return False
        if (not isinstance(ship.rescue_for, str) or type(ship.towing) is not bool
                or (ship.towing and (not ship.rescue_for or ship.handling))
                or type(ship.rescues) is not int or ship.rescues < 0
                or type(ship.helm_until) is not int or ship.helm_until < 0):
            return False
        if ship.rescue_for:
            victim = ships.get(ship.rescue_for)
            if (not isinstance(victim,dict) or ship.rescue_for in distressed
                    or type(ship.required) is not int or ship.required < 2
                    or victim.get("rescue_for") or victim.get("handling")
                    or not victim.get("destination") or victim.get("home") != ship.home
                    or victim.get("lane") != ship.lane or not ship.destination
                    or (victim.get("port"),victim.get("destination")) not in
                        ((ship.home,ship.destination),(ship.destination,ship.home))
                    or ship.port != ship.home or not ship.enlisted or ship.handling == "unload"
                    or ship.goods or ship.escrow or ship.commission or ship.hauls):
                return False
            distressed.add(ship.rescue_for)
        if not _valid_roll(ship, raw, people, reserved):
            return False
        counts[ship.home] = counts.get(ship.home, 0) + 1
        if counts[ship.home] > MAX_HOME or type(ship.held) is not bool:
            return False
        numbers = (ship.condition, ship.escrow, ship.commission, ship.departed, ship.checked,
                   ship.progress, ship.required, ship.deliveries, ship.fees, ship.handled, ship.yard_minutes)
        if (any(type(n) is not int or n < 0 for n in numbers)
                or not 1 <= ship.condition <= 100 or ship.checked < ship.departed
                or not isinstance(ship.goods, dict) or len(ship.goods) > 1):
            return False
        cargo = _staged(ship, raw, people, sealed)
        if cargo is None or ship.captain and ship.captain in officers:
            return False
        if ship.captain:
            officers.add(ship.captain)
        for item, qty in cargo.items():
            if (not isinstance(item, str) or ":" not in item or item in ("core:copper_coin", "core:book")
                    or type(qty) is not int or not 1 <= qty <= HOLD or ship.escrow % qty):
                return False
        if not ship.destination:
            if any((ship.lane, cargo, ship.escrow, ship.commission, ship.progress,
                    ship.required, ship.held)):
                return False
        elif (not ship.lane or ship.destination not in towns or ship.destination == ship.port
              or ship.home not in (ship.port, ship.destination) or ship.progress >= ship.required
              or (not cargo and not ship.rescue_for and (ship.destination != ship.home or ship.escrow or ship.commission))
              or (cargo and not 0 < ship.commission < ship.escrow)):
            return False
    return True
