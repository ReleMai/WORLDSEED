"""Persist a hull, its title and its one current freight contract across voyages."""
from dataclasses import dataclass, field

MAX_SHIPS = 128
MAX_HOME = 3
HOLD = 48
DECK_ROLES = ("mate", "boatswain")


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
            or ship.handled > sum(ship.goods.values()) or ship.handling and not cargo):
        return None
    return cargo


def valid_fleet(raw):
    ships = raw.get("merchant_ships", {})
    if not isinstance(ships, dict) or len(ships) > MAX_SHIPS:
        return False
    towns, people = raw.get("settlements", {}), raw.get("npcs", {})
    counts, sealed, officers = {}, set(), set()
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
              or (not cargo and (ship.destination != ship.home or ship.escrow or ship.commission))
              or (cargo and not 0 < ship.commission < ship.escrow)):
            return False
    return True
