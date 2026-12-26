"""Read-only choices for a currently visible context target."""
from __future__ import annotations

from collections import Counter

from worldseed.entities.components import Inventory
from worldseed.ui.auto_pickup import MAX_TARGET_DISTANCE, nearby_piles


def actors_at(sim, target):
    bounds = target.x, target.y, target.x, target.y, target.z
    creature_query = getattr(sim.state.creatures, 'near_rect', None)
    npc_query = getattr(getattr(sim, 'npcs', None), 'indexed_npcs_in_rect', None)
    # Older controllers can supply plain mappings without spatial indexes.
    creatures = creature_query(*bounds) if creature_query else sim.state.creatures.values()
    npcs = npc_query(*bounds) if npc_query else sim.state.npcs.values()
    cell = target.x, target.y, target.z
    creature = next((c for c in creatures if c.hp > 0 and (c.x,c.y,c.z) == cell), None)
    npc = next((n for n in npcs if n.alive and n.uid not in sim.state.interior_actors
                and (n.x,n.y,n.z) == cell), None)
    return creature, npc


def harvest_action(ctx, target, distance):
    """Return the selected feature, label and any reason to avoid committing."""
    sim = ctx.sim
    if distance > MAX_TARGET_DISTANCE:
        return None
    if target.z < 0:
        if distance <= 1 and sim.resources.is_harvestable(target):
            return None, 'Mine ' + sim.resources.description(target), ''
        return None
    # The pointer may be over a crowned tree well away from its grounded tile.
    # Never synthesize a missing resource from an unexplored region.
    read = getattr(sim.resources, 'prepared_feature_at', None)
    if not read:
        return None
    feature = read(target)
    if not feature or feature.stage != 'mature':
        return None
    definition = sim.registry.resources.get(feature.feature_id)
    if not definition or 'natural_container' in definition.tags:
        return None
    verb = 'Gather'
    if 'tree' in definition.tags:
        verb = 'Chop down'
    elif 'instant_pickup' in definition.tags:
        verb = 'Pick up'
    elif definition.required_tool_tag == 'pick':
        verb = 'Mine'
    label = f'{verb} {definition.name}'
    tool = definition.required_tool_tag
    if tool:
        inv = ctx.entities.get(ctx.player_id, Inventory)
        if sim.resources.tool_power(inv, tool) < definition.required_tool_power:
            return feature, f'{label} · needs {tool}', f'You need a suitable {tool} to harvest {definition.name}.'
    if distance > 1:
        label = 'Walk & ' + label[0].lower() + label[1:]
    return feature, label, ''


def _stack_rows(sim, stacks, verb, action):
    if not stacks:
        return []
    rows = []
    if len(stacks) > 1:
        rows.append((action, f'{verb} all ({sum(n for _,n in stacks)} items)'))
    for iid, count in stacks:
        item = sim.registry.items.get(iid)
        label = item.name if item else 'Item'
        key = 'pickup_stack:'+iid if len(stacks) > 1 else action
        rows.append((key, f'{verb} {label} ×{count}'))
    return rows


def floor_pickup_rows(sim, plan, actor, pile_uid):
    from worldseed.systems.interiors import reachable_floor_piles
    counts = Counter()
    for pile in reachable_floor_piles(plan, actor, pile_uid):
        counts.update(pile.items)
    verb = 'Pick up' if pile_uid else 'Pick up nearby'
    return _stack_rows(sim, sorted(counts.items()), verb, 'pickup')


def pickup_rows(sim, target, pile, distance):
    """Keep the entire pile reachable through the shared paged popup."""
    if distance > MAX_TARGET_DISTANCE:
        return []
    stacks = sorted((iid,n) for iid,n in pile.items.items() if n > 0)
    verb = 'Pick up' if distance <= 1 else 'Walk & pick up'
    action = 'pickup' if distance <= 1 else 'pickup_walk'
    rows = _stack_rows(sim, stacks, verb, action)
    extras = {iid for _, another in nearby_piles(sim, target)
              for iid, n in another.items.items() if n > 0}
    for iid, _ in stacks:
        item = sim.registry.items.get(iid)
        if item and iid in extras:
            rows.append(('pickup_same:'+iid, f'Collect nearby {item.name} · auto-walk'))
    return rows
