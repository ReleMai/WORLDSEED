"""Selected-order comparisons shared by the graphical workbench and terminal."""
from __future__ import annotations

from collections import Counter, defaultdict

from worldseed.systems.crafting_ingredients import allocate_tag_inputs
from worldseed.systems import crafting_variants as variants


PREFERENCES = {'auto': 'Auto', 'refined': 'Refined first', 'recovered': 'Recovered first'}
PREFERENCES.update({key:key.replace('_', ' ').title() for key in variants.TIERS})
PREFERENCES['wood'] = 'Wooden'


def order_preference(crafting, recipe, inv, requested):
    """Quote an available alternative when the default stock is missing.

    Explicit choices stay fixed even when supplies run out. Only the displayed
    choice is submitted, so queued or resumed work cannot silently substitute.
    """
    if requested in ('refined', 'recovered') and recipe.input_tags:
        return requested
    if requested in variants.TIERS and requested in variants.options(recipe, crafting.registry):
        return requested
    tiers = variants.tiers_in_pack(recipe, crafting.registry, inv)
    if tiers and crafting.resolve_inputs(recipe, inv) is None:
        for tier in tiers:
            if crafting.resolve_inputs(recipe, inv, preference=tier) is not None:
                return tier
    return 'auto'


def next_preference(quote):
    """Cycle the materials this order can actually spend."""
    choices = quote.get('material_choices', ())
    values = [p for choice in choices for p in choice['preferences']]
    current = quote.get('material_preference', 'auto')
    if not values:
        return 'auto'
    if any(p in variants.TIERS for p in values):
        # A single tier may also be the auto/refined/recovered allocation.
        index = next((i for i, c in enumerate(choices) if current in c["preferences"]), -1)
        return choices[(index+1) % len(choices)]["preferences"][0]
    return values[(values.index(current) + 1) % len(values)] if current in values else values[0]


def compare_materials(crafting, recipe, inv, preview, skill_level, work_bonus):
    """Compare one already scaled order. The command owns costs and output grades."""
    tiers = variants.tiers_in_pack(recipe, crafting.registry, inv)
    if not tiers and (not recipe.input_tags or preview['consumed'] is None):
        return []
    choices = []
    registry = crafting.registry
    priorities = variants.PRIORITIES if recipe.input_tags else ('auto',)
    for preference in priorities + tiers:
        result = preview if preference == preview['preference'] else crafting.preview(
            recipe, inv, preference=preference, skill_level=skill_level, work_bonus=work_bonus)
        costs = result['consumed']
        if costs is None:
            continue
        order = crafting.player_order(recipe, inv, preference=preference)
        # Count units across all roles once. A physical piece can satisfy two roles.
        used = Counter()
        for allocation in allocate_tag_inputs(order, inv, registry, preference=preference).values():
            used.update(allocation)
        lots = defaultdict(Counter)
        for row in result.get('ingredients', ()):
            lots[row['id']][row['quality'], row.get('source') or ''] += row['qty']
        pieces = []
        for iid, count in sorted(costs.items()):
            item = registry.items[iid]
            units = order.input_units.get(iid, 1)
            capacity = (count - order.inputs.get(iid, 0)) * units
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
        # A named choice pins that tier even if auto happens to agree now.
        if preference in variants.TIERS:
            choice['preferences'].insert(0, preference)
        else:
            choice['preferences'].append(preference)
        if preference in ('refined','recovered'):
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
    if any(key in variants.TIERS for key in choice['preferences']):
        name = choice['outputs'][0]['name']
        if 'auto' in choice['preferences']:
            name = 'Auto · ' + name
    elif set(choice['preferences']) == set(variants.PRIORITIES):
        name = 'All priorities match'
    grade = choice['outputs'][0].get('quality') if choice['outputs'] else None
    return name if grade is None else f'{name} · {grade}/100'


def piece_label(piece, *, include_lots=False):
    label = f"{piece['name']} ×{piece['qty']}"
    if piece['used'] and piece['units'] > 1 and piece['capacity'] == piece['qty'] * piece['units']:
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
