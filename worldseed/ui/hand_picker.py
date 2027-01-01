"""Compare the actual pieces in a pack stack. Only confirmation issues a command."""
from worldseed.entities.components import Inventory
from worldseed.sim.commands import ReadyWeaponCommand
from worldseed.systems.gear_appearance import UNMARKED, hand_pieces, piece_for
from worldseed.systems.gear_slots import in_hand
from .gear_text import trait_name
from .session import RouteState
from .widgets import select_menu


def stack_rows(sim, iid):
    item = sim.registry.items[iid]
    pack = sim.entities.get(sim.player_id, Inventory)
    copies = hand_pieces(sim.state, iid)
    held = in_hand(sim.state) == iid
    current = piece_for(sim.state, iid, carried=True)
    reference = current.uid if current else UNMARKED
    plain = pack.count(iid) - len(copies)
    rows = []
    for piece in [*copies, *([None] if plain > 0 else [])]:
        uid = piece.uid if piece else UNMARKED
        effects = sim.artifacts.describe_effects(piece) if piece else {}
        mark = piece.components.get('gear', {}) if piece else {}
        quality = piece.quality if piece else None
        condition = piece.condition if piece else 100
        stats = {}
        if item.weapon_damage:
            stats['Damage'] = max(1, item.weapon_damage * effects.get('damage_percent', 100) // 100)
        if item.category == 'tool':
            stats['Tool power'] = effects.get('tool_percent', 100)
        stats.update({'Quality': quality, 'Condition': condition,
                      'Durability': effects.get('durability_percent', 100),
                      'Trade value': effects.get('value_percent', 100)})
        material = piece.material if piece else item.material
        origin = {'body': 'Recovered', 'craft': 'Crafted', 'chest': 'Chest loot'}.get(mark.get('origin'), '')
        rows.append(dict(uid=uid, name=piece.name if piece else f'Standard {item.name} ×{plain}',
                         material=material, stats=stats, rarity=mark.get('rarity','Standard'),
                         held=held and uid == reference, reference=uid == reference,
                         traits=tuple((trait_name(k).capitalize(), n)
                                      for k,n in mark.get('traits',{}).items()),
                         origin=origin))
    return rows


def measure(key, value):
    if value is None:
        return '—'
    return str(value) + ('' if key in ('Damage', 'Quality') else '%')


def summary(row):
    caption = ' · '.join(f'{k} {measure(k,v)}' for k,v in row['stats'].items())
    return f"{row['name']} · {row['rarity']} · {caption}" + (' · In hand' if row['held'] else '')


def choose_hand(sim, term, iid):
    """Allow arbitrary pair comparisons, including different rolls of one material."""
    pid = sim.player_id
    if sim.entities.get(pid,Inventory).count(iid) < 2:
        return ReadyWeaponCommand(pid, iid)
    copies = stack_rows(sim, iid)
    if len(copies)==1 and copies[0]['uid']==UNMARKED:
        return ReadyWeaponCommand(pid, iid)
    reference = next((i for i,piece in enumerate(copies) if piece['reference']), 0)
    route = RouteState('compare', 'Compare equipment', selected=reference)
    rows = [(row['uid'], summary(row)) for row in copies]
    graphical = callable(getattr(term,'present_feature_menu',None))
    while True:
        data = dict(copies=copies, iid=iid, reference=reference)
        choice = select_menu(term, route.title, rows, state=route, presentation='hand_picker',
                             presentation_data=data, subtitle='' if graphical else 'Select a piece to compare.')
        if choice in (None, 'UI_ACTION:back', 'UI_ACTION:close_pack'):
            return None
        if choice.startswith('UI_ACTION:focus:'):
            route.selected = int(choice.rsplit(':', 1)[1])
            continue
        row = copies[route.selected]
        if not graphical:
            actions = [('UI_ACTION:pin', 'Compare other pieces against this one')]
            if row['stats']['Condition'] > 0:
                actions.insert(0, ('UI_ACTION:equip', 'Equip selected piece'))
            choice = select_menu(term, 'Compare equipment', actions,
                                 subtitle='Reference · '+summary(copies[reference])+'\nSelected · '+summary(row))
        if choice == 'UI_ACTION:pin':
            reference = route.selected
        elif choice in ('UI_ACTION:equip', row['uid']) and row['stats']['Condition'] > 0:
            return ReadyWeaponCommand(pid, iid, row['uid'])
