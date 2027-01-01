"""Selected-order comparisons shared by the graphical workbench and terminal."""
from __future__ import annotations

from collections import Counter, defaultdict

from worldseed.systems.crafting import batch_recipe
from worldseed.systems.crafting_ingredients import allocate_tag_inputs
from worldseed.systems import crafting_variants as variants
from worldseed.ui.recipe_orders import affordable_batches


PREFERENCES = {'auto': 'Auto', 'refined': 'Refined first', 'recovered': 'Recovered first'}
PREFERENCES.update({key:key.replace('_', ' ').title() for key in variants.TIERS})
PREFERENCES['wood'] = 'Wooden'
DISPLAY_ORDER = (*variants.PRIORITIES, 'wood', 'crude_metal', 'copper', 'bronze', 'iron', 'steel')


def describe_output(output, registry, preference):
    """Keep the chosen tier visible while short of supplies or resuming a paid order."""
    from worldseed.systems import arrows
    iid = arrows.product(output['id'], preference)
    if iid != output['id']:
        item = registry.items[iid]
        output.update(id=iid, name=item.name, material=item.material)
    item = registry.items[output['id']]
    output['show_finish'] = item.category in ('tool', 'weapon', 'armor')
    if not output.get('material'):
        from worldseed.systems.gear_traits import tier_name
        output['material'] = item.material
        if preference in variants.TIERS:
            output['material'] = 'core:' + preference
            output['name'] = tier_name(item, output['material'])
    material = registry.materials.get(output['material'])
    output['material_name'] = material.name if material else ''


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


def compare_materials(crafting, recipe, inv, preview, skill_level, work_bonus, *, batches, stations):
    """Compare the order with each affordable alternative, retaining smaller tiers."""
    registry = crafting.registry
    base = registry.recipes[recipe.id]
    current = preview['preference']
    maximum = affordable_batches(crafting, base, inv, stations, current)
    tiers = variants.tiers_in_pack(base, registry, inv)
    if not tiers and (not recipe.input_tags or preview['consumed'] is None):
        return [], maximum
    choices = []
    priorities = variants.PRIORITIES if recipe.input_tags else ('auto',)
    for preference in priorities + tiers:
        limit = maximum if preference == current else affordable_batches(crafting, base, inv, stations, preference)
        # A large order can exceed only one material's stock. Leave smaller
        # alternatives visible so Max can be used without resetting the order.
        size = min(batches, limit) if limit else batches
        candidate = recipe if size == batches else batch_recipe(base, size)
        result = preview if preference == current and size == batches else crafting.preview(
            candidate, inv, preference=preference, skill_level=skill_level, work_bonus=work_bonus)
        costs = result['consumed']
        if costs is None:
            continue
        for output in result['outputs']:
            describe_output(output, registry, preference)
        order = crafting.player_order(candidate, inv, preference=preference)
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
        choice = next((row for row in choices if row['pieces'] == pieces and row['max_batches'] == limit
                       and row['instances'] == instances and row['outputs'] == result['outputs']), None)
        if choice is None:
            choice = {'preferences': [], 'pieces': pieces, 'instances': instances,
                      'max_batches': limit, 'batches': size,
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
        key = choice['preferences'][0]
        choice.update(key=key, label=PREFERENCES[key], active=current in choice['preferences'])
        choice['changed'] = [p for p in choice['pieces'] if any(p not in alt['pieces'] for alt in choices)]
        choice['kept'] = [(name, inv.count(iid)) for iid, name in sorted(others.items())
                          if not any(p['id'] == iid for p in choice['pieces'])]
    choices.sort(key=lambda choice: DISPLAY_ORDER.index(choice['key']))
    return choices, maximum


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
        if choice['max_batches'] < quote['batches']:
            continue
        details = ', '.join(piece_label(p) for p in choice['changed'])
        label = choice_label(choice) + f" · Max ×{choice['max_batches']}" + (' · ' + details if details else '')
        rows.append((choice['key'], label))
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
