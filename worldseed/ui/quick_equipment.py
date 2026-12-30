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
    while True:
        choice = select_menu(term, nav.current.title, rows, state=nav.current,
                             presentation='field_slots',
                             presentation_data={'slot':key,'pins':pins},
                             subtitle='Choose gear to pin it. Press 1–8 in the field to equip or lower it.')
        if not choice:
            return ''
        if choice.startswith('UI_ACTION:slot:'):
            slot = choice.split(':')[-1]
            if slot in quick_equipment.KEYS:
                key = slot
                nav.current.title = f'Equipment slot {key}'
            continue
        if choice!='auto' and choice not in choices:
            return ''
        break
    sim.execute(BindQuickSlotCommand(actor, key, '' if choice == 'auto' else choice))
    return sim.log[-1].message if sim.log else ''


PACK = 'UI_ACTION:open_inventory'
QUICK = 'UI_ACTION:quick:'


def prompt_key(term):
    """Expose visible gear controls only while the caller can restore its prompt."""
    from .router import classify_key
    live = getattr(term, '_live_panels', None)
    if live:
        live.allow_gear = True
    try:
        key = term.read_key()
    finally:
        if live:
            live.allow_gear = False
    intent = classify_key(key)
    if intent.kind == 'direct_menu' and intent.value == 'i':
        return PACK
    return key


def handle_prompt(ctx, term, nav, key):
    """Keep the parent selection. Its owner rechecks reach and actions on return."""
    from worldseed.app import _inventory_menu
    from .router import classify_key
    if key == PACK:
        nav.push(RouteState('pack', 'Inventory'))
        push = getattr(term, 'push_floating_panel', None)
        if push:
            push()
        try:
            _inventory_menu(ctx, term)
        finally:
            if push:
                term.pop_floating_panel()
            nav.pop()
    elif key and key.startswith(QUICK) and key[len(QUICK):] in quick_equipment.KEYS:
        result = activate(ctx, term, classify_key(key[len(QUICK):]))
        if getattr(term, '_live_panels', None):
            term._live_panels.refresh()
        return result
    else:
        return None
    if getattr(term, '_live_panels', None):
        term._live_panels.refresh()
    item = ctx.sim.registry.items.get(in_hand(ctx.sim.state))
    return 'In hand · ' + item.name if item else 'Hands free'
