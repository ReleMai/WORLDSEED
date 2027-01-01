"""Bind the gear in a validated loot transaction before its ownership transfer."""
from .gear_traits import is_gear, roll_gear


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
            if "gear" not in gear.components and "crafting" not in gear.components:
                # Legacy heirlooms keep their name, dye and wear record.
                name = gear.name
                roll_gear(gear, item, sim.seed, origin, key)
                if name and name != item.name:
                    gear.name = name
        if quantity == 1:
            label = gear.name
    return label
