"""Selected-order comparisons shared by the graphical workbench and terminal."""
from __future__ import annotations

from collections import Counter, defaultdict

from worldseed.systems.crafting_ingredients import allocate_tag_inputs


PREFERENCES = {'auto': 'Auto', 'refined': 'Refined first', 'recovered': 'Recovered first'}


def compare_materials(crafting, recipe, inv, preview, skill_level, work_bonus):
    """Compare one already scaled order. The command owns costs and output grades."""
    if not recipe.input_tags or preview['consumed'] is None:
        return []
    choices = []
    registry = crafting.registry
    for preference in PREFERENCES:
        result = preview if preference == preview['preference'] else crafting.preview(
            recipe, inv, preference=preference, skill_level=skill_level, work_bonus=work_bonus)
        costs = result['consumed']
        if costs is None:
            continue
        # Count units across all roles once. A physical piece can satisfy two roles.
        used = Counter()
        for allocation in allocate_tag_inputs(recipe, inv, registry, preference=preference).values():
            used.update(allocation)
        lots = defaultdict(Counter)
        for row in result.get('ingredients', ()):
            lots[row['id']][row['quality'], row.get('source') or ''] += row['qty']
        pieces = []
        for iid, count in sorted(costs.items()):
            item = registry.items[iid]
            units = recipe.input_units.get(iid, 1)
            capacity = (count - recipe.inputs.get(iid, 0)) * units
            pieces.append({'id': iid, 'name': item.name, 'qty': count, 'left': inv.count(iid) - count,
                           'used': used[iid], 'capacity': capacity, 'units': units, 'source': item.crafting_source,
                           'lots': lots[iid]})
        # Equal item counts can still spend different tracked artifacts.
        instances = sorted(result.get('artifact_uids', ()))
        choice = next((row for row in choices if row['pieces'] == pieces
                       and row['instances'] == instances and row['outputs'] == result['outputs']), None)
        if choice is None:
            choice = {'preferences': [], 'pieces': pieces, 'instances': instances,
                      'outputs': result['outputs'], 'fallback': {}}
            choices.append(choice)
        choice['preferences'].append(preference)
        if preference != 'auto':
            choice['fallback'][preference] = [p['name'] for p in pieces
                                              if p['used'] and p['source'] != preference]
    # Highlight just the parts that change, while retaining every cost for inspection.
    others = {p['id']: p['name'] for alt in choices for p in alt['pieces']}
    for choice in choices:
        choice['changed'] = [p for p in choice['pieces'] if any(p not in alt['pieces'] for alt in choices)]
        choice['kept'] = [(name, inv.count(iid)) for iid, name in sorted(others.items())
                          if not any(p['id'] == iid for p in choice['pieces'])]
    return choices


def choice_label(choice):
    name = ' / '.join(PREFERENCES[p] for p in choice['preferences'])
    if len(choice['preferences']) == len(PREFERENCES):
        name = 'All priorities match'
    grade = choice['outputs'][0].get('quality') if choice['outputs'] else None
    return name if grade is None else f'{name} · {grade}/100'


def piece_label(piece, *, include_lots=False):
    label = f"{piece['name']} ×{piece['qty']}"
    if piece['used'] and piece['units'] > 1:
        label += f" · {piece['used']}/{piece['capacity']} units"
    if include_lots:
        for (quality, source), count in piece['lots'].items():
            prefix = f'{count} × ' if len(piece['lots']) > 1 else ''
            label += f" · {prefix}q{quality}" + (' ' + source if source else '')
    return label


def choice_notes(choice, preference):
    kept = choice['kept'] + [(p['name'], p['left']) for p in choice['pieces'] if p['left']]
    if kept:
        yield 'Keep ' + ', '.join(f'{name} ×{count}' for name, count in kept)
    if fallback := choice['fallback'].get(preference):
        yield 'Fallback stock · ' + ', '.join(fallback)


def terminal_material_rows(quote):
    """Short menu entries. Use terminal_material_detail for the full pageable cost."""
    rows = []
    for choice in quote.get('material_choices', ()):
        details = ', '.join(piece_label(p) for p in choice['changed'])
        label = choice_label(choice) + (' · ' + details if details else '')
        rows.append((choice['preferences'][0], label))
    return rows


def terminal_material_detail(quote, preference):
    choice = next(row for row in quote['material_choices'] if preference in row['preferences'])
    lines = [choice_label(choice)]
    lines.extend('Spend ' + piece_label(piece, include_lots=True) for piece in choice['pieces'])
    lines.extend(choice_notes(choice, preference))
    for row in quote['inputs']:
        if row.get('retained'):
            lines.append(f"Retain {row['name']} ×{row['need']}")
    for name, have, need in quote['tools']:
        lines.append(f"Retain {name.replace('_', ' ')} tool · quality {have}/{need}")
    for item in choice['outputs']:
        lines.append(f"Make {item['name']} ×{item['qty']}")
        lines.extend(item.get('benefits', ()))
    return lines
