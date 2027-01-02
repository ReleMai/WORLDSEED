"""Pair-aware fittings. Existing hands and legs entries remain single physical sets."""
SLOTS = ('head', 'neck', 'body', 'shirt', 'abdomen', 'left_arm', 'right_arm',
         'left_hand', 'right_hand', 'left_leg', 'right_leg', 'left_foot', 'right_foot',
         'hand', 'offhand', 'left_ring', 'right_ring', 'necklace', 'earrings')

PAIRS = {'hands': ('left_hand', 'right_hand'), 'legs': ('left_leg', 'right_leg')}


def hand_tool(item):
    """Hand equipment references one carried unit, unlike worn armor."""
    return bool(item and not item.weapon_damage and not item.equip_slot and
                (item.category == 'tool' or item.tool_qualities or item.tool_power))


def valid_held_tool(raw):
    held = raw.get("player_held_tool", "")
    return isinstance(held, str) and (not held or (":" in held and not raw.get("player_readied_weapon")))


def selected_implement(state):
    return getattr(state,'player_readied_weapon','') or getattr(state,'player_held_tool','')


def in_hand(state):
    # Sling the selected implement while shouldering a kill. Dressing the
    # supported body or lowering it restores access without minting a knife.
    return "" if getattr(state,"carried_carcass",None) else selected_implement(state)


def held_item(state, inv, registry, *, dressing=False):
    """Resolve one usable implement. Pack stock is ownership, not readiness."""
    iid = selected_implement(state) if dressing else in_hand(state)
    item = registry.items.get(iid)
    if not item or inv.count(iid) <= 0:
        return None
    if item.two_handed and state.player_equipment.get("offhand"):
        return None
    if state.player_readied_weapon:
        return item if item.weapon_damage > 0 else None
    return item if hand_tool(item) else None


def held_quality(state, inv, registry, key):
    item = held_item(state, inv, registry)
    return tool_rating(state, registry, item, item.quality(key)) if item else 0


def tool_rating(state, registry, item, base, *, owner='player'):
    """Scale an existing capability. A bonus cannot create a missing skill."""
    if base <= 0 or item.category != 'tool' or not getattr(state, 'artifacts', None):
        return base
    from .artifacts import ArtifactSystem
    artifacts = ArtifactSystem(state, registry, b'')
    instance = artifacts.best_owned(item.id, owner)
    if instance is None or 'gear' not in instance.components:
        return base
    percent = artifacts.describe_effects(instance)['tool_percent']
    return scaled_power(base, percent)


def scaled_power(base, percent):
    """Shared integer rating for tool checks and previews of unequipped gear."""
    return max(1, (base * percent + 50) // 100) if base > 0 else 0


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
