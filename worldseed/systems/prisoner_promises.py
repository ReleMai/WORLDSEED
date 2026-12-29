"""One voluntary bargain per captive, payable only when actually released."""
from worldseed.entities.components import Inventory
from .artifacts import transfer_inventory_metadata
from .outlaws import COIN


def offers(sim, district, npc):
    prior = district.get("promises", {}).get(npc.uid)
    if prior:
        return [("promise", "Remind me what you promised")] if prior["status"] == "active" else []
    rows = []
    if npc.wealth > 0:
        rows.append(("promise:cash", f"Arrange an escape · {min(20,npc.wealth)}c on release"))
    for item, quantity in sorted(npc.inventory.items()):
        if (item not in sim.registry.items or item in (COIN, "core:cell_key", "core:book")
                or quantity <= tuple(npc.equipment.values()).count(item)):
            continue
        rows.append(("promise:" + item, f"Arrange ransom · {sim.registry.items[item].name} on release"))
        break
    return rows


def agree(sim, d, npc, action):
    if action not in dict(offers(sim, d, npc)):
        return "I can’t make that bargain."
    if action != "promise":
        kind = action.partition(":")[2]
        item = COIN if kind == "cash" else kind
        qty = min(20, npc.wealth) if item == COIN else 1
        d.setdefault("promises", {})[npc.uid] = dict(status="active", item=item, quantity=qty)
    row = d["promises"][npc.uid]
    reward = describe(sim, row)
    return (f"Get me out and I’ll give you {reward}. Lift the keeper’s key, pick the lock, "
            "or pay 35 copper for my release.")


def describe(sim, row):
    if row["item"] == COIN:
        return f"{row['quantity']} copper"
    return sim.registry.items[row["item"]].name


def fulfill(sim, d, uid):
    row = d.get("promises", {}).get(uid)
    if not row or row["status"] != "active":
        return ""
    npc = sim.state.npcs[uid]
    item, qty = row["item"], row["quantity"]
    # No duplicate escrow. A victim robbed while captive cannot pay twice.
    if item == COIN and npc.wealth >= qty:
        npc.wealth -= qty
    elif item != COIN and npc.inventory.get(item, 0) > tuple(npc.equipment.values()).count(item):
        npc.inventory[item] -= 1
        if not npc.inventory[item]:
            del npc.inventory[item]
        transfer_inventory_metadata(sim.state, sim.registry, {item: 1}, uid, "player",
                                    sim.clock.minute, "Prisoner’s promise")
    else:
        row["status"] = "failed"
        return " The prisoner no longer has the promised reward."
    sim.entities.get(sim.player_id, Inventory).add(item, qty)
    row["status"] = "paid"
    return f" The prisoner gives you {describe(sim, row)} as promised."


def journal(sim, d, add):
    for uid, row in d.get("promises", {}).items():
        name = sim.state.npcs[uid].name if uid in sim.state.introduced_npcs else "A prisoner"
        reward = describe(sim, row)
        status = row["status"]
        instruction = {"active": "Use the keeper’s key, pick the gate or pay 35 copper.",
                       "paid": "The prisoner walked free and kept the promise.",
                       "failed": "The promised reward is no longer available."}[status]
        add("Quests", "escape:" + uid, f"Free {name}", status.title(),
            "Promised on release · " + reward, instruction)
