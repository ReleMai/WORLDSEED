"""Choose an anatomical slot without changing gear while the menu is open."""
from worldseed.sim.commands import EquipCommand
from worldseed.systems.gear_slots import PAIRS, fits, storage_key
from .widgets import select_menu


def fit_label(item):
    slot = item.equip_slot
    if slot in PAIRS:
        return f"both {slot}"
    if len(fits(item)) == 2:
        return "either " + slot.split('_', 1)[1]
    return slot.replace('_', ' ')


def equip_label(item):
    if item.equip_slot in PAIRS:
        return "Fit pair"
    return "Choose side" if len(fits(item)) == 2 else "Equip"


def choose_wear(sim, term, item):
    slots = fits(item)
    if item.equip_slot in PAIRS or len(slots) != 2:
        return EquipCommand(sim.player_id, item.id)

    gear = sim.state.player_equipment
    rows = []
    for slot in slots:
        key = storage_key(gear, slot)
        old = sim.registry.items.get(gear.get(key))
        detail = "Empty"
        if old:
            action = "Remove pair" if key in PAIRS else "Replace"
            detail = f"{action} · {old.name}"
        rows.append((slot, f"{slot.replace('_', ' ').capitalize()} · {detail}"))

    initial = next((i for i, s in enumerate(slots) if storage_key(gear, s) not in gear), 0)
    choice = select_menu(term, f"Equip {item.name}", rows, initial=initial)
    return EquipCommand(sim.player_id, item.id, choice) if choice in slots else None
