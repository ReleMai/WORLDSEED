"""One custody reference per physical load. Vehicles contain slot references, never copies."""
from dataclasses import dataclass, field

MAX_CARGO, MAX_CARTS = 1024, 256
WAGON_SLOTS = 8
# Tare (g), payload (g), internal volume (ml)
SIZES = {"crate": (4500, 45000, 52000), "barrel": (6500, 65000, 80000),
         "bundle": (300, 42000, 120000), "boulder": (1000, 80000, 60000)}


@dataclass(slots=True)
class Cargo:
    uid: str
    kind: str
    holder: str
    items: dict[str, int] = field(default_factory=dict)
    owner: str = "player"


@dataclass(slots=True)
class Cart:
    uid: str
    x: int
    y: int
    z: int
    puller: str = ""
    animal: str = ""
    owner: str = "player"
    draft_uid: str = ""
    home_x: int = 0
    home_y: int = 0
    work: int = 0
    distance: int = 0
    idle_hours: int = 0


def loads(state, holder):
    return tuple(sorted((c for c in getattr(state, "cargo", {}).values() if c.holder == holder),
                        key=lambda c: c.uid))


def slots(cart):
    return 6 if cart.animal else 3


def held(state):
    return next((c for c in getattr(state, "cargo", {}).values() if c.holder == "player"), None)


def pulling(state):
    return next((c for c in getattr(state, "carts", {}).values() if c.puller == "player"), None)


def ground(pos):
    return f"ground:{pos.x},{pos.y},{pos.z}"


def cargo_errors(raw):
    carts, cargo = raw.get("carts", {}), raw.get("cargo", {})
    if (not isinstance(carts, dict) or not isinstance(cargo, dict)
            or len(carts) > MAX_CARTS or len(cargo) > MAX_CARGO):
        yield "invalid cargo or cart table"
        return
    yield from _market_errors(raw, carts, cargo)
    yield from _team_errors(raw, carts)
    if not carts and not cargo:
        return
    pullers = set()
    capacity = {"player": 1}
    if isinstance(raw.get("npcs"), dict):
        capacity.update(dict.fromkeys(raw["npcs"], 1))
    actors = set(capacity)
    if isinstance(raw.get("caravans"), dict):
        for key, train in raw["caravans"].items():
            n = train.get("wagons", 0) if isinstance(train, dict) else 0
            if type(n) is int and n > 0:
                capacity[key] = n * WAGON_SLOTS
    for uid, row in carts.items():
        try:
            v = Cart(**row)
        except TypeError:
            yield "invalid cart record"
            return
        if (v.uid != uid or not all(isinstance(s, str) for s in (uid, v.owner, v.animal, v.puller))
                or not uid or not v.owner or uid in capacity
                or any(type(n) is not int for n in (v.x, v.y, v.z))
                or v.puller and (v.puller in pullers or v.puller not in actors)):
            yield "invalid cart or duplicate puller"
            return
        if v.puller:
            pullers.add(v.puller)
        capacity[uid] = slots(v)
    for uid, row in cargo.items():
        try:
            c = Cargo(**row)
        except TypeError:
            yield "invalid freight record"
            return
        if (c.uid != uid or not all(isinstance(s, str) and s for s in (uid, c.owner, c.kind, c.holder))
                or c.kind not in SIZES or uid in capacity or not isinstance(c.items, dict)
                or any(not isinstance(g, str) or ":" not in g or type(n) is not int or n <= 0
                       for g, n in c.items.items())):
            yield "invalid freight contents"
            return
        if c.holder.startswith("depot:") and c.holder[6:] in raw.get("settlements", {}):
            capacity.setdefault(c.holder, MAX_CARGO)
        if c.holder.startswith("ground:"):
            parts = c.holder[7:].split(",")
            if len(parts) != 3 or not all(s.removeprefix("-").isdigit() and len(s) < 20 for s in parts):
                yield "invalid ground cargo address"
                return
            capacity.setdefault(c.holder, 1)
        if capacity.get(c.holder, 0) <= 0:
            yield "cargo has no free slot or valid holder"
            return
        capacity[c.holder] -= 1
    if any(not capacity[uid] and not _loading(raw, uid) for uid in pullers):
        yield "puller also carrying freight"
    if ((not capacity["player"] or "player" in pullers) and (raw.get("player_held_tool") or raw.get("player_readied_weapon")
            or raw.get("carried_carcass") or (raw.get("player_equipment") or {}).get("offhand"))):
        yield "occupied player hands"


def _team_errors(raw, carts):
    """A pen member is either roaming or harnessed, never both."""
    from .draft_profiles import COW, PROFILES
    team = raw.get("draft_animals", {})
    roaming, settlements = raw.get("creatures", {}), raw.get("settlements", {})
    if (not isinstance(team, dict) or len(team) > len(carts)
            or team and not (isinstance(roaming, dict) and isinstance(settlements, dict))):
        yield "invalid draft animal table"
        return
    seen = set()
    for key, row in carts.items():
        if not isinstance(row, dict):
            continue
        uid, species = row.get("draft_uid", ""), row.get("animal", "")
        if (not isinstance(uid, str) or species not in ("", *PROFILES)
                or type(row.get("home_x", 0)) is not int or type(row.get("home_y", 0)) is not int
                or any(type(row.get(k, 0)) is not int or not 0 <= row.get(k, 0) <= limit
                       for k, limit in (("work", 2000000), ("distance", 2000000000), ("idle_hours", 1000)))):
            yield "invalid draft cart"
            return
        if not uid:
            if (species and ("draft_uid" in row or species != COW)) or row.get("work", 0):
                yield "missing draft animal identity"
                return
            continue
        ox = team.get(uid)
        if (uid in seen or uid in roaming or not isinstance(ox, dict)
                or ox.get("uid") != uid or ox.get("domestic") is not True
                or not species or ox.get("species_id") != species
                or not isinstance(ox.get("name"), str) or not ox["name"]
                or any(type(ox.get(k)) is not int for k in ("x", "y", "z", "last_need_minute"))
                or ox.get("z") != 0 or ox.get("last_need_minute") < 0
                or any(type(ox.get(k)) is not int or not 0 <= ox[k] <= 100
                       for k in ("hp", "hunger", "thirst", "stamina", "pain"))
                or not ox["hp"] or type(ox.get("last_product_day")) is not int or ox["last_product_day"] < -1
                or not isinstance(ox.get("pen_id"), str)
                or (not ox["pen_id"] and (uid != "draft-legacy:"+str(key) or species != COW))
                or (ox["pen_id"] and (not isinstance(ox.get("settlement_id"), str)
                    or ox["settlement_id"] not in settlements
                    or row.get("owner", "player") not in ("player", ox["settlement_id"])))):
            yield "invalid draft animal or duplicate custody"
            return
        seen.add(uid)
    if seen != team.keys():
        yield "orphan draft animal"


def _loading(raw, uid):
    """A dock worker reserves their cart while strapping the next load in place."""
    if uid == "player":
        return False
    actor = raw["npcs"][uid]
    tasks = actor.get("tasks") if isinstance(actor, dict) else None
    if not isinstance(tasks, list) or not tasks or not isinstance(tasks[0], dict):
        return False
    task = tasks[0]
    return (task.get("kind") == "perform" and task.get("action") in
            ("dock_stow", "dock_store", "workplace_stow", "workplace_dropoff"))


def _market_errors(raw, carts, cargo):
    orders = raw.get("workplace_shipments", {})
    if not isinstance(orders, dict):
        yield "invalid workplace shipment table"
        return
    for uid, order in orders.items():
        if not isinstance(order, dict) or not order.get("parcel_uid"):
            continue
        key = order["parcel_uid"]
        if key != "cargo:" + str(uid):
            yield "invalid market parcel reference"
            return
        if order.get("status") != "carried":
            if key in cargo:
                yield "inactive order still holds cargo"
            continue
        parcel = cargo.get(key)
        if not isinstance(parcel, dict) or parcel.get("owner") != uid or order.get("quantity") != 0:
            yield "invalid market cargo custody"
            return
        holder = parcel.get("holder")
        cart = carts.get(holder) if isinstance(holder, str) else None
        actor = cart.get("puller") if isinstance(cart, dict) else holder
        items = parcel.get("items")
        if (actor != order.get("carrier_uid") or not isinstance(items, dict)
                or list(items) != [order.get("item_id")]):
            yield "wrong carrier or contents for market cargo"
            return
