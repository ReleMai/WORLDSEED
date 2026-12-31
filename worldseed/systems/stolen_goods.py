"""Theft provenance follows physical quantities. These rows never create stock."""
from __future__ import annotations

from collections import Counter
from worldseed.entities.components import Inventory

COIN = "core:copper_coin"
PLAYER = "player"
_FIELDS = {"item_id", "quantity", "owner", "settlement", "faction", "source", "origin", "minute"}


def valid(rows):
    if not isinstance(rows, dict):
        return False
    for holder, lots in rows.items():
        if (not isinstance(holder, str) or not holder or not holder.isprintable()
                or len(holder) > 500 or not isinstance(lots, list) or not lots):
            return False
        for row in lots:
            if not isinstance(row, dict) or set(row) != _FIELDS:
                return False
            if (type(row["quantity"]) is not int or row["quantity"] <= 0
                    or type(row["minute"]) is not int or row["minute"] < 0):
                return False
            for key in _FIELDS - {"quantity", "minute"}:
                value = row[key]
                if not isinstance(value, str) or len(value) > 500 or value and not value.isprintable():
                    return False
            if ":" not in row["item_id"] or not row["owner"]:
                return False
    return True


def records(state, holder=PLAYER):
    return getattr(state, "player_stolen_goods", {}).get(holder, ())


def count(state, item_id, *, owner="", holder=PLAYER):
    return sum(r["quantity"] for r in records(state, holder)
               if r["item_id"] == item_id and (not owner or r["owner"] == owner))


def mark(state, item_id, quantity, *, owner, settlement="", faction="", source="", origin="",
         minute=0, holder=PLAYER):
    if quantity <= 0:
        return
    lot = dict(item_id=item_id, owner=owner, settlement=settlement, faction=faction,
               source=source, origin=origin)
    lots = state.player_stolen_goods.setdefault(holder, [])
    # One entry per distinct origin, even after repeated visits to the same stall.
    for record in lots:
        if all(record[key] == value for key, value in lot.items()):
            record["quantity"] += quantity
            record["minute"] = max(record["minute"], minute)
            return
    lots.append(dict(lot, quantity=quantity, minute=minute))


def take(state, item_id, quantity, *, holder=PLAYER, owner="", lot=None):
    """Remove provenance for units already removed by a physical transaction."""
    moved = []
    for row in tuple(records(state, holder)):
        if quantity <= 0:
            break
        if (row["item_id"] != item_id or owner and row["owner"] != owner
                or lot is not None and row is not lot):
            continue
        n = min(quantity, row["quantity"])
        moved.append(dict(row, quantity=n))
        quantity -= n
        row["quantity"] -= n
        if not row["quantity"]:
            state.player_stolen_goods[holder].remove(row)
            if not state.player_stolen_goods[holder]:
                del state.player_stolen_goods[holder]
    return moved


def relocate(state, items, source, destination):
    """Move marked units first between pack, containers, and ground piles."""
    if not records(state, source) or source == destination:
        return 0
    moved = 0
    for item_id, quantity in items.items():
        for lot in take(state, item_id, quantity, holder=source):
            mark(state, **lot, holder=destination)
            moved += lot["quantity"]
    return moved


def storage_transfer(state, items, source, destination):
    def storage(key):
        return key.startswith(("ground:", "container:")) or ":pile:" in key
    if (source == PLAYER or storage(source)) and (destination == PLAYER or storage(destination)):
        return relocate(state, items, source, destination)
    return 0


def reconcile(state, inventory):
    """After ordinary use or crafting, keep marks only on surviving units.

    The player also owns worn items that aren't counted in the loose pack.
    """
    rows = records(state)
    if not rows:
        return
    held = Counter(state.player_equipment.values())
    used = Counter()
    for row in rows:
        iid = row["item_id"]
        left = inventory.count(iid) + held[iid] - used[iid]
        row["quantity"] = max(0, min(left, row["quantity"]))
        used[iid] += row["quantity"]
    rows[:] = [r for r in rows if r["quantity"]]
    if not rows:
        del state.player_stolen_goods[PLAYER]


def claim_name(state, lot):
    owner = lot["owner"]
    if owner in state.npcs and owner in state.introduced_npcs:
        return state.npcs[owner].name
    sid = lot["settlement"]
    if sid in state.settlements and sid in state.discovered_settlements:
        return state.settlements[sid].name
    return "Unknown owner"


COOLING_PERIOD = 30 * 1440


def record(sim, item_id, quantity, *, owner, settlement="", source, origin="", witness_uids=None):
    """Taking property and being observed are separate events."""
    from . import justice, livery
    state = sim.state
    actor = state.npcs.get(owner)
    town = state.settlements.get(settlement)
    faction = livery.faction(sim, actor) if actor else town.faction_id if town else ""
    previous = count(state, item_id)
    inv = sim.entities.get(getattr(sim,"player_id",1), Inventory)
    # A previously marked item recovered from storage already has provenance.
    remaining = inv.count(item_id) + tuple(state.player_equipment.values()).count(item_id) - previous
    mark(state, item_id, min(quantity, remaining), owner=owner, settlement=settlement,
         faction=faction or "", source=source, origin=origin, minute=sim.clock.minute)
    justice.theft(sim, item_id, owner=owner, settlement=settlement, witness_uids=witness_uids)


def protected(state, item_id, buyer, minute, *, market=False):
    """Another resident is not the original owner. A market recognizes its own stock."""
    return sum(r["quantity"] for r in records(state) if r["item_id"] == item_id
               and (r["owner"] == buyer or market and r["settlement"] == buyer)
               and minute - r["minute"] < COOLING_PERIOD)


def refused(sim, inv, item_id, amount, buyer, *, market=False):
    if not records(sim.state):
        return False
    lock = protected(sim.state, item_id, buyer, sim.clock.minute, market=market)
    return lock > 0 and amount > inv.count(item_id) - lock


def sold(sim, item_id, amount, buyer, *, market=False, destination=""):
    """A completed sale must not erase the marks on a different owner's units."""
    for row in tuple(records(sim.state)):
        if row["item_id"] != item_id or not amount:
            continue
        matching = row["owner"] == buyer or market and row["settlement"] == buyer
        if matching and sim.clock.minute - row["minute"] < COOLING_PERIOD:
            continue
        n = min(amount, row["quantity"])
        for moved in take(sim.state, item_id, n, lot=row):
            if destination:
                mark(sim.state, holder=destination, **moved)
        amount -= n


def return_claim(sim, item_id, owner):
    """Return the claimant's full stack. A vault can contain thousands of coins."""
    if item_id == COIN:
        state=sim.state
        inv=sim.entities.get(sim.player_id,Inventory)
        npc=state.npcs.get(owner)
        lot=next((r for r in records(state) if r["item_id"]==item_id and r["owner"]==owner),None)
        if not lot:
            return False
        recipient=npc if npc and npc.alive else state.settlements.get(lot["settlement"])
        quantity=min(lot["quantity"],inv.count(item_id))
        if not quantity or not recipient or not inv.remove(item_id,quantity):
            return False
        take(state,item_id,quantity,lot=lot)
        recipient.wealth+=quantity
        return True
    state = sim.state
    # A bulky harvest can trigger a challenge while the bundle still lies at
    # the player's feet. Transfer just that marked bundle into the same return
    # path as loose produce, and include seeds taken from the same parcel.
    if getattr(state, "cargo", None) and hasattr(sim, "player_pos"):
        from .cargo_state import loads, ground
        for cargo in loads(state, ground(sim.player_pos)):
            if cargo.kind != "bundle" or set(cargo.items) != {item_id}:
                continue
            if not any(row["source"] == "field" and row["owner"] == owner
                       and row["item_id"] == item_id and row["quantity"] == cargo.items[item_id]
                       for row in records(state, cargo.uid)):
                continue
            sim.entities.get(sim.player_id, Inventory).add(item_id, cargo.items[item_id])
            relocate(state, cargo.items, cargo.uid, PLAYER)
            del state.cargo[cargo.uid]
    fields = {row["origin"] for row in records(state) if row["source"] == "field"
              and row["owner"] == owner and row["item_id"] == item_id}
    returned=False
    while surrender(sim,item_id,owner):
        returned=True
    if returned and fields:
        for row in tuple(records(state)):
            if row["source"] == "field" and row["owner"] == owner and row["origin"] in fields:
                for _ in range(row["quantity"]):
                    if not surrender(sim, row["item_id"], owner, lot=row):
                        break
    return returned


def surrender(sim, item_id, owner, *, lot=None):
    """Return exactly one unit, including its worn artifact where applicable."""
    from .artifacts import transfer_inventory_metadata
    state = sim.state
    row = next((r for r in records(state)
                if r["owner"] == owner and r["item_id"] == item_id and (lot is None or r is lot)), None)
    if not row:
        return False
    inv = sim.entities.get(sim.player_id, Inventory)
    npc = state.npcs.get(owner)
    town = state.settlements.get(row["settlement"])
    district = state.frontier.get(row["settlement"])
    container = state.containers.get(row["origin"])
    if npc and npc.alive:
        stock, recipient = npc.inventory, npc.uid
    elif container:
        stock, recipient = container.items, "container:" + container.uid
    elif district and row["source"] in ("armory", "loot_tent"):
        stock = district["stores" if row["source"] == "armory" else "loot"]
        recipient = row["origin"]
    elif town:
        stock, recipient = town.stocks, town.uid
    else:
        return False
    slot = next((slot for slot, iid in state.player_equipment.items() if iid == item_id), "")
    artifact = ""
    if slot:
        del state.player_equipment[slot]
        artifact = state.player_equipped_artifacts.pop(slot, "")
    elif not inv.remove(item_id, 1):
        return False
    if state.player_readied_weapon == item_id:
        state.player_readied_weapon = ""
    take(state, item_id, 1, lot=row)
    if item_id == "core:cell_key" and district and npc:
        post = npc.backstory.get("post")
        if post in district.get("keys", ()):
            district["keys"].remove(post)
    if item_id == COIN and (town or npc and npc.alive):
        target = npc if npc and npc.alive else town
        target.wealth += 1
    else:
        stock[item_id] = stock.get(item_id, 0) + 1
    if artifact and artifact in state.artifacts:
        sim.artifacts.transfer_uid(artifact, recipient, sim.clock.minute, "Returned property")
    else:
        transfer_inventory_metadata(state, sim.registry, {item_id: 1}, PLAYER, recipient,
                                    sim.clock.minute, "Returned property", move_claims=False)
    return True
