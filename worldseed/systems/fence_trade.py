"""District fencing trades real units from the tent or a fence's own pack."""
from collections import Counter

from worldseed.entities.components import Inventory
from . import road_companies, stolen_goods
from .artifacts import available_inventory_quantity, transfer_inventory_metadata
from .outlaws import COIN
from .progression import award

# The marked price is the same on both sides of the counter. No resale loop.
JOBS = {"pike": ("Lift a watch pike", "Take a watch pike from the armory or a local guard.", 88),
        "supplies": ("Supplies for the road", "Steal food, medicine or tools in the settlement.", 32)}


def _jobs(d):
    charter = road_companies.charter(d)
    if charter:
        yield charter.request, (charter.title, charter.terms, charter.payment)
    yield from JOBS.items()


def price(sim, item_id, holder):
    item = sim.registry.items[item_id]
    value = max(1, item.base_value)
    exceptional = value >= 75 or bool({"precious", "valuable", "gem", "jewelry"} & set(item.tags))
    if "durable" in item.tags:
        value, named = sim.artifacts.trade_quote(item_id, holder, 1, value)
        exceptional |= bool(named)
    return value if exceptional else max(1, value // 2)


def _eligible(sim, item_id):
    if item_id not in sim.registry.items or item_id in (COIN, "core:cell_key"):
        return False
    return not {"key", "currency"} & set(sim.registry.items[item_id].tags)


def _free(sim, inv, item_id):
    return available_inventory_quantity(sim.state, inv, item_id) - int(sim.state.player_readied_weapon == item_id)


def offers(sim, d, fence):
    """All prices are per unit. Quotes are recomputed on command execution."""
    inv = sim.entities.get(sim.player_id, Inventory)
    worn = Counter(fence.equipment.values())
    for prefix, stock, holder in (("buy:", d["loot"], d["sites"].get("loot_tent",d["sites"]["captain_pavilion"])),
                                  ("stock:", fence.inventory, fence.uid),
                                  ("sell:", inv.items, "player")):
        for item, quantity in sorted(stock.items()):
            if not _eligible(sim, item) or quantity < 1:
                continue
            if prefix == "stock:" and quantity <= worn[item]:
                continue
            if prefix == "sell:" and (_free(sim, inv, item) < 1
                    or stolen_goods.refused(sim, inv, item, 1, fence.uid)):
                continue
            cost = price(sim, item, holder)
            amount = stolen_goods.count(sim.state, item, holder=holder)
            label = sim.registry.items[item].name + (" · stolen" if amount else "")
            verb = "Sell" if prefix == "sell:" else "Buy"
            yield prefix + item, f"{verb} {label} · {cost}c"


def _deliver(sim, fence, item, cost, *, lot=None, quantity=1, unmarked=False):
    inv = sim.entities.get(sim.player_id, Inventory)
    if cost > fence.wealth:
        return "My purse is light. Bring it back after I make a sale."
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, item, quantity, cost, False):
        return reason
    reserved = stolen_goods.count(sim.state, item) if unmarked else 0
    if _free(sim, inv, item) - reserved < quantity or not inv.remove(item, quantity):
        return "Put that item in your pack first."
    fence.inventory[item] = fence.inventory.get(item, 0) + quantity
    fence.wealth -= cost
    inv.add(COIN, cost)
    if lot is not None:
        for moved in stolen_goods.take(sim.state, item, quantity, lot=lot):
            stolen_goods.mark(sim.state, holder=fence.uid, **moved)
    elif not unmarked:
        stolen_goods.sold(sim, item, quantity, fence.uid, destination=fence.uid)
    transfer_inventory_metadata(sim.state, sim.registry, {item: quantity}, "player", fence.uid,
                                sim.clock.minute, "Sold to a fence")
    return ""


def exchange(sim, d, fence, action):
    if action not in dict(offers(sim, d, fence)):
        return "That offer has changed."
    kind, _, item = action.partition(":")
    if kind == "sell":
        cost = price(sim, item, "player")
        problem = _deliver(sim, fence, item, cost)
        if problem:
            return problem
        return f"That’s worth {cost} copper. Keep my name out of it."
    inv = sim.entities.get(sim.player_id, Inventory)
    stock, holder = ((d["loot"], d["sites"].get("loot_tent",d["sites"]["captain_pavilion"])) if kind == "buy"
                     else (fence.inventory, fence.uid))
    cost = price(sim, item, holder)
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, item, 1, cost):
        return reason
    if not inv.remove(COIN, cost):
        return f"Come back with {cost} copper."
    fence.wealth += cost
    stock[item] -= 1
    if not stock[item]:
        del stock[item]
    inv.add(item, 1)
    stolen_goods.relocate(sim.state, {item: 1}, holder, "player")
    transfer_inventory_metadata(sim.state, sim.registry, {item: 1}, holder, "player",
                                sim.clock.minute, "Bought from a fence")
    sim.crafting.sync_discoveries(inv)
    return f"Here’s your {sim.registry.items[item].name.lower()}. That’ll be {cost} copper."


def candidate(sim, d, key):
    inv = sim.entities.get(sim.player_id, Inventory)
    local = road_companies.charter(d)
    if local and key == local.request:
        for item in road_companies.cargo(sim, d, local):
            if (_eligible(sim, item) and
                    _free(sim, inv, item) - stolen_goods.count(sim.state, item) >= local.quantity):
                return {"item_id": item, "units": local.quantity}
        return None
    for row in stolen_goods.records(sim.state):
        i = row["item_id"]
        if row["settlement"] != d["town"] or not _eligible(sim, i) or _free(sim, inv, i) < 1:
            continue
        if row["source"] in ("loot_tent", "raid") or row["owner"].startswith("bandit:"):
            continue
        item = sim.registry.items[i]
        if key == "pike" and i == "core:watch_pike":
            return row
        if key == "supplies" and (item.nutrition or item.tool_qualities
                or {"tool", "medicine", "food"} & set(item.tags)):
            return row


def requests(sim, d):
    for key, (title, _, fee) in _jobs(d):
        if key == "pike" and "armory" not in d["sites"] and not d.get("requests", {}).get(key):
            continue
        status = d.get("requests", {}).get(key)
        if status == "paid":
            continue
        prefix = "Accept" if not status else "Review"
        if status:
            lot = candidate(sim, d, key)
            if lot:
                prefix = "Deliver " + sim.registry.items[lot["item_id"]].name
                if lot.get("units", 1) > 1:
                    prefix += f" × {lot['units']}"
        yield "request:" + key, f"{prefix} · {title} · {fee}c"


def contract(sim, d, fence, key):
    if "request:" + key not in dict(requests(sim, d)):
        return "That job is closed."
    _, detail, fee = dict(_jobs(d))[key]
    sid = d["town"]
    town = sim.state.settlements[sid]
    if not d.get("requests", {}).get(key):
        d.setdefault("requests", {})[key] = "active"
        if key not in JOBS:
            if key == "core:tide_catch":
                d["catch_after"] = sim.clock.minute
            return f"{detail} I’ll pay {fee} copper."
        sim.state.discovered_settlements = sorted(set(sim.state.discovered_settlements) | {sid})
        return f"{town.name}, near {town.x}, {town.y}. {detail} Bring it to me for {fee} copper."
    lot = candidate(sim, d, key)
    if not lot:
        if key not in JOBS:
            return detail
        return f"{detail} I need proof it came from {town.name}."
    if key in JOBS:
        problem = _deliver(sim, fence, lot["item_id"], fee, lot=lot)
    else:
        problem = _deliver(sim, fence, lot["item_id"], fee, quantity=lot["units"], unmarked=True)
    if problem:
        return problem
    d["requests"][key] = "paid"
    if key == "core:tide_catch":
        d.pop("catch_after")
    award(sim, 45)
    if key not in JOBS:
        return f"Just what I needed. Here’s your {fee} copper."
    return f"That’s the one. Here’s your {fee} copper."


def journal(sim, d, add):
    for key, status in d.get("requests", {}).items():
        title, detail, fee = dict(_jobs(d))[key]
        town = sim.state.settlements[d["town"]]
        action = f"The fence paid {fee} copper." if status == "paid" else (
            f"Return one marked item to the fence for {fee} copper.")
        location = f"{town.name} · {town.x}, {town.y}"
        if key not in JOBS:
            x, y = d["doors"].get("loot_tent", d["camp"])
            location = f"{d['name']} · {x}, {y}"
            if status == "active":
                action = f"Take the goods to the fence for {fee} copper."
        add("Quests", "fence:" + d["town"] + key, title, status.title(), location, detail, action)
