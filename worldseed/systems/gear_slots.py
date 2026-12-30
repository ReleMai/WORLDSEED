"""Pair-aware fittings. Existing hands and legs entries remain single physical sets."""
SLOTS = ('head', 'neck', 'body', 'shirt', 'abdomen', 'left_arm', 'right_arm',
         'left_hand', 'right_hand', 'left_leg', 'right_leg', 'left_foot', 'right_foot',
         'hand', 'offhand', 'left_ring', 'right_ring', 'necklace', 'earrings')

PAIRS = {'hands': ('left_hand', 'right_hand'), 'legs': ('left_leg', 'right_leg')}


def hand_tool(item):
    """A non-weapon tool can be shown in hand while remaining in the pack."""
    return bool(item and not item.weapon_damage and not item.equip_slot and
                (item.category == 'tool' or item.tool_qualities or item.tool_power))


def valid_held_tool(raw):
    held = raw.get("player_held_tool", "")
    return isinstance(held, str) and (not held or (":" in held and not raw.get("player_readied_weapon")))


def in_hand(state):
    return getattr(state,'player_readied_weapon','') or getattr(state,'player_held_tool','')


def fits(item):
    slot = item.equip_slot
    if slot in PAIRS:
        return PAIRS[slot]
    if slot and slot.startswith('left_'):
        return slot, 'right_' + slot[5:]
    return (slot,) if slot else ()


def storage_key(equipment, slot):
    """Resolve the occupied part back to the one inventory unit that covers it."""
    for key in equipment:
        if slot in PAIRS.get(key, (key,)):
            return key
    return slot


def fitting(equipment, item, requested=''):
    options = fits(item)
    if requested and requested not in options and requested != item.equip_slot:
        return None, ()
    if item.equip_slot in PAIRS:
        key, occupied = item.equip_slot, options
    else:
        key = requested or next((s for s in options if storage_key(equipment, s) not in equipment), item.equip_slot)
        occupied = (key,)
    displaced = dict.fromkeys(storage_key(equipment, s) for s in occupied)
    return key, tuple(k for k in displaced if k in equipment)


def protects(slot, part, group, item):
    if group not in item.coverage:
        return False
    if slot in ('neck', 'abdomen') or slot.startswith(('left_', 'right_')):
        return slot == part
    return True
