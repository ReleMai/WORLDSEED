"""Transient controls shared by the Recipes and Workshops tabs."""
from dataclasses import dataclass

from worldseed.systems.crafting import MAX_BATCHES
from worldseed.systems.crafting_ingredients import max_recipe_batches
from worldseed.systems.crafting_variants import TIERS, select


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


def terminal_order_rows(recipe, quote, inventory, registry, verb):
    if quote['missing']:
        return [('view', 'Needs ' + ' · '.join(quote['missing']))]
    count = max_recipe_batches(recipe, inventory.items, registry, quote['batch_limit'])
    for choice in quote.get("material_choices", ()):
        preferred = choice["preferences"][0]
        if preferred in TIERS:
            order = select(recipe, registry, preferred)
            count = max(count, max_recipe_batches(order, inventory.items, registry, quote['batch_limit']))
    rows = []
    for n in range(1, count+1):
        result = ', '.join(f"{item['name']} ×{item['qty']*n}" for item in quote['outputs'])
        rows.append((str(n), f"{verb} ×{n} · {quote['minutes']*n} min · {result}"))
    return rows


@dataclass
class RecipeOrder:
    recipe_id: str = ''
    batches: int = 1

    def quantity(self, rid):
        return self.batches if rid == self.recipe_id else 1

    def adjust(self, recipe, action):
        delta = 1 if action == 'UI_ACTION:batch:plus' else -1
        limit = 1 if recipe.process else MAX_BATCHES
        self.batches = max(1, min(limit, self.quantity(recipe.id) + delta))
        self.recipe_id = recipe.id


def restore_selection(state, rows, completed):
    # Crafting can move a row between ready and missing sections.
    state.selected = next((i for i, row in enumerate(rows) if row[0] == completed), state.selected)
