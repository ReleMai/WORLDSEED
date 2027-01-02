"""Transient controls shared by the Recipes and Workshops tabs."""
from collections import Counter
from dataclasses import dataclass

from worldseed.systems.crafting import MAX_BATCHES, batch_recipe


PRODUCT_TYPES = {
    'tool': 'Tools', 'weapon': 'Weapons', 'armor': 'Armor',
    'material': 'Materials', 'food': 'Food', 'medicine': 'Medicine', 'utility': 'Supplies',
}


def product_type(registry, recipe):
    """Classify the main product once, without counting byproducts as extra recipes."""
    category = registry.items[next(iter(recipe.outputs))].category
    if category == 'ammo':
        return 'weapon'
    if category == 'resource':
        return 'material'
    return category if category in PRODUCT_TYPES else 'utility'


def type_tabs(registry, recipes):
    """Only learned techniques in the current station or category contribute."""
    counts = Counter(product_type(registry, recipe) for recipe in recipes)
    return [('all', 'All', len(recipes))] + [(key, title, counts[key])
            for key, title in PRODUCT_TYPES.items() if counts[key]]


def type_selection(action, tabs):
    _, marker, key = action.partition('UI_ACTION:type:')
    return key if marker and any(key == candidate for candidate, _, _ in tabs) else None


def affordable_batches(crafting, recipe, inv, stations, preference):
    """Use the actual command gates, then solve the scaled bills including perk discounts."""
    if not crafting.can_craft(recipe.id, inv, stations, preference=preference)[0]:
        return 0
    low, high = 1, 1 if recipe.process else MAX_BATCHES
    while low < high:
        mid = (low + high + 1) // 2
        if crafting.resolve_inputs(batch_recipe(recipe, mid), inv, preference=preference) is None:
            high = mid - 1
        else:
            low = mid
    return low


def explain_station(sim, recipe, missing, notes):
    """Replace a proximity prompt only when weather disabled that station."""
    station = recipe.station
    warning = getattr(sim, 'station_weather_warning', None)
    if not station or not warning or not any(m.startswith('station: ') for m in missing):
        return missing
    # Several learned recipes can share a fire. Cache only during this projection.
    if station not in notes:
        notes[station] = warning(station)
    if not notes[station]:
        return missing
    return [notes[station] if m.startswith('station: ') else m for m in missing]


def matches_recipe(registry, recipe, query):
    if not query:
        return True
    names = [recipe.name, recipe.category or '', recipe.skill, *recipe.input_tags]
    if recipe.station in registry.structures:
        names.append(registry.structures[recipe.station].name)
    for iid in (*recipe.inputs, *recipe.catalysts, *recipe.outputs):
        if iid in registry.items:
            names.append(registry.items[iid].name)
    return query.strip().replace('_', ' ').casefold() in ' '.join(names).replace('_', ' ').casefold()


def terminal_order_rows(recipe, quote, inventory, registry, verb, *, choice=None):
    if quote['missing']:
        return [('view', 'Needs ' + ' · '.join(quote['missing']))]
    count = choice['max_batches'] if choice else quote['max_batches']
    outputs = choice['outputs'] if choice else quote['outputs']
    rows = []
    for n in range(1, count+1):
        result = ', '.join(f"{item['name']} ×{item['qty']*n}" for item in outputs)
        cap = ' · Max' if n == count else ''
        rows.append((str(n), f"{verb} ×{n}{cap} · {quote['minutes']*n} min · {result}"))
    return rows


@dataclass
class RecipeOrder:
    recipe_id: str = ''
    batches: int = 1

    def quantity(self, rid):
        return self.batches if rid == self.recipe_id else 1

    def adjust(self, recipe, action, quote=None):
        if quote and (quote.get('project') or quote.get('wheel')):
            return
        limit = 1 if recipe.process else MAX_BATCHES
        if action == 'UI_ACTION:batch:max':
            amount = (quote or {}).get('max_batches', 0)
            if not amount:
                return
        else:
            amount = self.quantity(recipe.id) + (1 if action == 'UI_ACTION:batch:plus' else -1)
        self.batches = max(1, min(limit, amount))
        self.recipe_id = recipe.id


def restore_selection(state, rows, completed):
    # Crafting can move a row between ready and missing sections.
    state.selected = next((i for i, row in enumerate(rows) if row[0] == completed), state.selected)
