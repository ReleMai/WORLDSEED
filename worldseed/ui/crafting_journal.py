"""Read-only projection of learned recipes and recent experiment chronology."""
from __future__ import annotations


def crafting_journal_data(registry, state):
    known = set(state.player_discovered_recipes) if state.player_crafting_discovery_enabled else set(registry.recipes)
    recent = list(reversed(getattr(state, 'player_crafting_log', ())[-80:]))
    entries = []
    seen = set()

    def append(recipe_id, record=None):
        if recipe_id in seen or recipe_id not in known or recipe_id not in registry.recipes:
            return
        seen.add(recipe_id)
        recipe = registry.recipes[recipe_id]
        entries.append({'id': recipe_id, 'name': recipe.name,
                        'minute': record.get('minute') if record else None,
                        'ingredients': list(record.get('ingredients', ())) if record else [],
                        'requires': [f"{registry.items[iid].name} ×{qty}" for iid,qty in recipe.inputs.items()
                                     if iid in registry.items] +
                                    [f"{tag.replace('_',' ').title()} ×{qty}" for tag,qty in recipe.input_tags.items()],
                        'outputs': [{'id': iid, 'name': registry.items[iid].name, 'qty': qty}
                                    for iid, qty in recipe.outputs.items() if iid in registry.items]})

    latest = None
    for record in recent:
        rid = record.get('recipe_id')
        if rid not in known or rid not in registry.recipes:
            continue
        append(rid, record)
        for other in record.get('also_learned', ()):
            append(other, record)
        if latest is None:
            latest = dict(entries[0], learned_together=len(entries))
    # Older saves retain their complete known catalogue even without chronology.
    for recipe_id in sorted(known, key=lambda rid: (registry.recipes[rid].name, rid) if rid in registry.recipes else ('', rid)):
        append(recipe_id)
    return {'learned_history': entries, 'learned_count': len(entries), 'latest_result': latest}
