"""Bind the gear in a validated loot transaction before its ownership transfer."""
from .gear_traits import is_gear, roll_gear


def _mark(gear, item, seed, origin, key):
    if "gear" not in gear.components and "crafting" not in gear.components:
        name = gear.name
        roll_gear(gear, item, seed, origin, key)
        if name and name != item.name:
            gear.name = name
    return gear


def next_piece(sim, holder, item, stock, origin=""):
    """Project the first transferable unit. No UID allocation, inventory edit or discovery."""
    from copy import deepcopy
    state = sim.state
    bucket = getattr(state, "_gear_index", {}).get((holder, item.id), ())
    piece = next((state.artifacts[uid] for uid in sorted(bucket)
                  if uid in state.artifacts and state.artifacts[uid].condition > 0), None)
    if not origin:
        return piece
    key = f"{holder}|{item.id}|{stock}"
    if piece:
        return _mark(deepcopy(piece), item, sim.seed, origin, key)
    return sim.artifacts.create(item.id, "unknown maker", sim.clock.minute, owner=holder,
                                origin=origin, origin_key=key, preview=True)


def bind_recovered(sim, origin, holder, item_id, quantity, stock):
    """Use real stock slots and reveal an individual title only for a single unit."""
    item = sim.registry.items[item_id]
    if not is_gear(item):
        return item.name
    # The metadata transfer uses this exact order. Leave maker marks, prior
    # discoveries and the rest of the holder's inventory alone.
    existing = sim.artifacts.trade_candidates(item_id, holder)
    label = item.name
    for index in range(quantity):
        key = f"{holder}|{item_id}|{stock-index}"
        if index >= len(existing):
            gear = sim.artifacts.create(item_id, "unknown maker", sim.clock.minute,
                                        owner=holder, origin=origin, origin_key=key)
        else:
            gear = existing[index]
            _mark(gear, item, sim.seed, origin, key)
        if quantity == 1:
            label = gear.name
    return label
