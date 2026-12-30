"""Quick equipment interaction. Menu browsing never changes a binding."""
from worldseed.entities.components import Inventory
from worldseed.sim.commands import BindQuickSlotCommand
from worldseed.systems import quick_equipment
from worldseed.systems.gear_slots import in_hand
from .session import NavigationStack, RouteState
from .widgets import select_menu


def activate(ctx, term, intent):
    sim, actor = ctx.sim, ctx.player_id
    inv = ctx.entities.get(actor, Inventory)
    key = intent.value
    if intent.kind == 'quick':
        command = quick_equipment.shortcut(sim.state, inv, ctx.registry, actor, key)
        if command is not None:
            sim.execute(command)
            return sim.log[-1].message if sim.log else ''
    nav = NavigationStack(RouteState('quick-equipment', f'Equipment slot {key}'))
    choices = quick_equipment.candidates(inv, ctx.registry)
    choices.sort(key=lambda iid: ctx.registry.items[iid].name)
    held = in_hand(sim.state)
    pins = sim.state.player_quick_slots
    rows = [('auto', 'Automatic · show available gear')]
    for iid in choices:
        slot = next((s for s, item in pins.items() if item == iid), '')
        suffix = ' · in hand' if held == iid else ''
        if slot:
            suffix += f' · slot {slot}'
        rows.append((iid, ctx.registry.items[iid].name + suffix))
    choice = select_menu(term, nav.current.title, rows, state=nav.current,
                         subtitle='Pin a tool or weapon. Press its number to equip or lower it.')
    if not choice:
        return ''
    sim.execute(BindQuickSlotCommand(actor, key, '' if choice == 'auto' else choice))
    return sim.log[-1].message if sim.log else ''
