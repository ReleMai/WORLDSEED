"""Persist a hull, its title and its one current freight contract across voyages."""
from dataclasses import dataclass, field

MAX_SHIPS = 128
MAX_HOME = 3
HOLD = 48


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


def valid_fleet(raw):
    ships = raw.get("merchant_ships", {})
    if not isinstance(ships, dict) or len(ships) > MAX_SHIPS:
        return False
    towns, people = raw.get("settlements", {}), raw.get("npcs", {})
    counts = {}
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
                   ship.progress, ship.required, ship.deliveries, ship.fees)
        if (any(type(n) is not int or n < 0 for n in numbers)
                or not 1 <= ship.condition <= 100 or ship.checked < ship.departed
                or not isinstance(ship.goods, dict) or len(ship.goods) > 1):
            return False
        for item, qty in ship.goods.items():
            if (not isinstance(item, str) or ":" not in item or item in ("core:copper_coin", "core:book")
                    or type(qty) is not int or not 1 <= qty <= HOLD or ship.escrow % qty):
                return False
        if not ship.destination:
            if any((ship.lane, ship.goods, ship.escrow, ship.commission, ship.progress,
                    ship.required, ship.held)):
                return False
        elif (not ship.lane or ship.destination not in towns or ship.destination == ship.port
              or ship.home not in (ship.port, ship.destination) or ship.progress >= ship.required
              or (not ship.goods and (ship.destination != ship.home or ship.escrow or ship.commission))
              or (ship.goods and not 0 < ship.commission < ship.escrow)):
            return False
    return True
