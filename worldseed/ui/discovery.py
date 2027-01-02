"""Spoiler-safe, transient workbench projections shared by both front ends."""
from __future__ import annotations

from collections import Counter

from worldseed.content.item_catalog import ordered_items
from worldseed.ui.crafting_journal import crafting_journal_data


def valid_samples(samples, inventory):
    """A companion panel or world action may have spent some staged items."""
    available = Counter(inventory.items)
    kept = []
    for item in samples:
        if available[item] > 0:
            kept.append(item)
            available[item] -= 1
    return kept


def discovery_data(sim, registry, inventory, samples, nearby, station):
    crafting = sim.crafting
    known = {recipe.id for recipe in crafting.discovered_recipes(inventory)}
    pools = crafting.discovery_pools(inventory.items)
    uses = crafting.discovery_pools(inventory.items, learned_uses=known)
    entries = {}
    for item in ordered_items(registry.items[i] for i in inventory.items if i in registry.items):
        count = inventory.count(item.id)
        pool = pools.get(item.id, ())
        learned = uses.get(item.id, ())
        if not (pool or learned) or count <= 0:
            continue
        entries[item.id] = dict(name=item.name, count=count, tags=list(item.tags), can_stage=bool(pool),
                                known_recipes=[r.name for r in learned],
                                learned_ids=[r.id for r in learned])
    stations = {r.station for r in registry.recipes.values() if r.station}
    reachable = sorted(nearby & stations)
    def label(sid):
        structure = registry.structures.get(sid)
        return structure.name if structure else sid.split(':')[-1].replace('_', ' ').title()
    tabs = [{'id': '', 'name': 'Field'}] + [dict(id=s, name=label(s)) for s in reachable]
    if station not in reachable:
        station = ''
    if samples and (not station or not crafting.pot_candidates(tuple(samples),inventory,station)):
        station = crafting.nearby_experiment_site(tuple(samples), inventory, reachable) or station
    # Multiple recipes can now point to the same workshop in one trial.
    locations = dict.fromkeys((h.get('item_id'), h['station_id'])
                              for h in sim.state.player_crafting_hints if h.get('recipe_id') not in known)
    clues = [dict(item_id=item, station_name=label(sid)) for item,sid in locations]
    status = crafting.experiment_status(tuple(samples), inventory, station)
    status['mix_state'] = {'ready': 'green', 'partial': 'yellow'}.get(status['state'], 'red')
    if status.get('hint_station'):
        sid = status['hint_station']
        status['hint_name'] = label(sid)
        warning = getattr(sim, 'station_weather_warning', None)
        if sid not in nearby and warning:
            status['station_warning'] = warning(sid)
    return dict(items=entries, selected_items=tuple(samples), discovery_station=station,
                discovery_stations=tabs, known_hints=clues, **status,
                **crafting_journal_data(registry, sim.state))


def experiment_message(data):
    state = data.get('state')
    if state == 'hint':
        if data.get('station_warning'):
            return data['hint_name'] + ' · ' + data['station_warning']
        return 'Clue saved · Try the ' + data.get('hint_name', 'workshop')
    if state == 'known':
        return 'Already learned · ' + ', '.join(data.get('known_exact', ()))
    if state == 'legacy':
        return 'All techniques are available in Recipes.'
    if not data.get('selected_items'):
        return 'Add up to five samples. Remove any to undo.'
    if data.get('mix_state') == 'green':
        if len(data['selected_items'])==1:
            if data.get('station_warning'):
                return 'Try this mix in the field. '+data['hint_name']+' · '+data['station_warning']
            return 'Study one sample to learn every match. You keep the sample.'
        return 'Research an idea. You keep these materials.'
    if data.get('mix_state') == 'yellow':
        return 'Promising · Try adding another material.'
    return 'No new match · Change a sample.'


def discovery_result(state, known_before, previous_hint, registry):
    """The hint list rolls over at capacity. Its length cannot identify a new clue."""
    learned = set(state.player_discovered_recipes) - known_before
    if learned:
        log=getattr(state,'player_crafting_log',())
        idea=log[-1].get('recipe_id') if log else None
        return (idea if idea in learned else sorted(learned)[0]), ''
    hints = state.player_crafting_hints
    if hints and hints[-1] != previous_hint:
        station = registry.structures.get(hints[-1]['station_id'])
        return '', (station.name if station else 'Workshop') + ' clue · Samples kept'
    return '', ''
