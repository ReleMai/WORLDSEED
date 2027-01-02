"""Quick keys point to item types, never to copies of equipment or stock."""
from __future__ import annotations

from .gear_slots import hand_tool, in_hand

KEYS = tuple("12345678")


def valid_bindings(data):
    return (isinstance(data, dict) and len(data) <= len(KEYS)
            and all(k in KEYS and isinstance(v, str) and 2 < len(v) <= 160
                    and all(v.partition(':')[::2]) and v.isprintable()
                    for k, v in data.items())
            and len(set(data.values())) == len(data))


def eligible(item):
    # Line and lures are used with a held rod and cannot substitute for it.
    return bool(item and (item.weapon_damage > 0 or
                          (hand_tool(item) and "fishing_line" not in item.tags
                           and "fishing_lure" not in item.tags)))


def candidates(inv, registry):
    return sorted(iid for iid, count in inv.items.items()
                  if count > 0 and eligible(registry.items.get(iid)))


def slots(state, inv, registry):
    """Unpinned positions offer carried implements in deterministic ID order."""
    pins = getattr(state,'player_quick_slots',{})
    reserved = set(pins.values())
    available = iter(iid for iid in candidates(inv, registry) if iid not in reserved)
    return tuple(pins[key] if key in pins else next(available, '') for key in KEYS)


def bind(state, inv, registry, key, iid):
    if key not in KEYS:
        return "Unknown equipment slot."
    if iid and (not eligible(registry.items.get(iid)) or inv.count(iid) <= 0):
        return "Choose a carried tool or weapon."
    pins = state.player_quick_slots.copy()
    previous = next((slot for slot, item in pins.items() if item == iid), None)
    old = pins.pop(key, '')
    if previous and previous != key:
        del pins[previous]
        if old:
            pins[previous] = old
    if iid:
        pins[key] = iid
    if not valid_bindings(pins):
        return "Invalid equipment shortcut."
    state.player_quick_slots = pins
    name = registry.items[iid].name if iid else 'Automatic'
    return f"Slot {key} · {name}"


def shortcut(state, inv, registry, actor, key):
    """Dispatch the normal hand command. A stale pin never equips another item."""
    from worldseed.sim.commands import ClearReadyWeaponCommand, ReadyWeaponCommand
    iid = slots(state, inv, registry)[KEYS.index(key)]
    if not iid or inv.count(iid) <= 0 or not eligible(registry.items.get(iid)):
        return None
    if iid == in_hand(state):
        return ClearReadyWeaponCommand(actor)
    return ReadyWeaponCommand(actor, iid)


def valid_protection(data):
    return (isinstance(data, list) and len(data) <= 4096 and
            all(isinstance(i,str) and 2<len(i)<=160 and i.isprintable()
                and all(i.partition(':')[::2]) for i in data) and len(set(data)) == len(data))


def protect(state, inv, registry, iid):
    if iid not in registry.items or inv.count(iid)<1:
        return "Choose a stack in your pack."
    if iid in state.protected_stacks:
        state.protected_stacks.remove(iid)
        return "Drop and salvage protection removed."
    if len(state.protected_stacks)>=4096:
        return "Clear an old protection first."
    state.protected_stacks.append(iid)
    return f"{registry.items[iid].name} protected from dropping and salvaging."
