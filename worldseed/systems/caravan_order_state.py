"""A freight note is either an unfilled request or one exact sealed lot."""
from collections import Counter
from dataclasses import dataclass, fields

GUILDS = ("trade", "craft", "commons")
MAX_ORDERS = 256
LOCAL_LIMIT = 32
PLAYER_LIMIT = 6
LIFETIME = 14*1440


@dataclass(slots=True)
class FreightOrder:
    uid: str
    town_uid: str
    requester_uid: str
    item_id: str
    quantity: int
    limit: int
    guild: str
    created: int
    # Requests become sealed cargo only after a supplier is paid. Consignments
    # start packed inside or sealed at a public frontage. Neither is counted
    # a second time in an open wagon stack.
    status: str = "open"
    train_uid: str = ""
    site_uid: str = ""
    paid: int = 0
    received: int = -1
    door_uid: str = ""  # The exact public landing reached from an enclosed shop.


def reserved(state, train):
    if not train.uid:
        return 0
    return sum(o.quantity for o in state.freight_orders.values() if o.train_uid == train.uid)


def valid_contracts(raw):
    towns, trains = raw.get("settlements", {}), raw.get("caravans", {})
    orders = raw.get("freight_orders", {})
    if not all(isinstance(rows, dict) for rows in (towns, trains, orders)) or len(orders) > MAX_ORDERS:
        return False
    for town in towns.values():
        if not isinstance(town, dict):
            return False
        funds, day = town.get("guild_funds", {}), town.get("guild_day", -1)
        if (not isinstance(funds, dict) or type(day) is not int or day < -1
                or any(k not in GUILDS or type(v) is not int or v < 0 for k, v in funds.items())):
            return False
    space, counts, players = Counter(), Counter(), 0
    claims = set()
    names = {f.name for f in fields(FreightOrder)}
    legacy = names - {"door_uid"}
    numbers = {"quantity", "limit", "created", "paid", "received"}
    for uid, o in orders.items():
        if (not isinstance(o, dict) or set(o) not in (names, legacy)
                or any(type(o[k]) is not int for k in numbers)
                or any(not isinstance(o[k], str) or len(o[k]) > 512 for k in o.keys()-numbers)):
            return False
        town, wagon, status = o["town_uid"], o["train_uid"], o["status"]
        site, owner, amount = o["site_uid"], o["requester_uid"], o["quantity"]
        if (uid != o["uid"] or not uid.startswith("core:freight:") or town not in towns
                or not owner or ":" not in o["item_id"] or o["guild"] not in GUILDS
                or not 1 <= amount <= 24 or not 1 <= o["limit"] <= 1000000 or o["created"] < 0
                or not 0 <= o["paid"] <= o["limit"]*amount):
            return False
        if (status not in ("open", "packed", "sealed", "aboard", "ready")
                or (o.get("door_uid") and status != "sealed")
                or bool(wagon) != (status == "aboard")
                or (status == "ready") != (o["received"] >= 0)
                or o["received"] < -1 or (status == "ready" and o["received"] < o["created"])
                or (site and (status == "open" or owner == "player" or o["paid"]))
                or (not site and (status in ("packed", "sealed") or (status != "open") != bool(o["paid"])))):
            return False
        identity = (town, "consignment", owner) if site else (town, owner == "player", o["item_id"])
        if (identity in claims or (site and (o["guild"] != "trade" or amount > 3))
                or (owner == "player" and o["guild"] != "trade")
                or (status == "ready" and not site and owner != "player")):
            return False
        claims.add(identity)
        counts[town] += 1
        players += owner == "player"
        if wagon:
            c = trains.get(wagon)
            if (not isinstance(c, dict) or c.get("status") != "traveling"
                    or (site and c.get("home_uid") != town)
                    or town not in (c.get("home_uid"),c.get("market_uid"),c.get("destination"))):
                return False
            space[wagon] += amount
    for uid, occupied in space.items():
        c = trains[uid]
        contents = c.get("goods", {})
        if (type(c.get("capacity")) is not int or not isinstance(contents, dict)
                or any(type(q) is not int or q < 0 for q in contents.values())
                or occupied + sum(contents.values()) > c["capacity"]):
            return False
    return players <= PLAYER_LIMIT and max(counts.values(), default=0) <= LOCAL_LIMIT
