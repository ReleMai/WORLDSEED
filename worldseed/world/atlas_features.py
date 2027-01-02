"""Cell-exact chart impressions, copied from the player's observations."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Feature:
    kind: str
    label: str
    group: str = ''


def _name(table, key):
    return getattr(table.get(key), 'name', '') or key.split(':')[-1].replace('_', ' ').title()


def _cell(memory, row, registry):
    for obj in row.objects:
        if obj.kind == 'job_notice':
            yield Feature('board', 'Job board · '+obj.category.replace('_',' ').title(),obj.uid)
        elif obj.kind == 'noticeboard':
            yield Feature('board', 'Mission board' if obj.content_id=='core:market_notices'
                          else _name({},obj.content_id))
    if row.shell_key:
        seen = memory.shell(row.shell_key)
        label = seen.shell.function.replace('_', ' ').title() if seen else 'House'
        yield Feature('door' if row.door else 'house', label, seen.shell.uid if seen else row.shell_key)
        return
    for obj in row.objects:
        if obj.kind == 'roof':
            yield Feature('house', 'Roof')
        elif obj.kind in ('structure','settlement_piece'):
            table = registry.structures if obj.kind == 'structure' else registry.settlement_pieces
            name = _name(table, obj.content_id)
            if (obj.category in ('board','noticeboard') or {'board','noticeboard'} & set(obj.tags)
                    or obj.content_id.endswith(('_board',':noticeboard','_notices'))):
                yield Feature('board', 'Bounty board' if obj.content_id=='core:bounty_board' else name)
            elif obj.content_id == 'core:campfire' or 'shelter' in obj.tags:
                yield Feature('camp', name)
            elif obj.category == 'road' or 'road' in obj.tags or 'bridge' in obj.tags:
                yield Feature('road', name)
            elif 'fence' in obj.tags:
                yield Feature('fence', name)
            elif obj.category == 'wall' or 'wall' in obj.tags:
                yield Feature('house', name)
            elif 'door' in obj.tags:
                yield Feature('door', name)
            elif not obj.ground:
                yield Feature('landmark', name)
        elif obj.kind == 'crop':
            yield Feature('crop', _name(registry.crops, obj.content_id))
    if row.resource and row.resource[1] != 'depleted':
        key, stage = row.resource
        definition = registry.resources.get(key)
        kind = 'tree' if 'tree' in getattr(definition, 'tags', ()) else 'resource'
        label = _name(registry.resources, key)
        if stage == 'stump':
            label += ' · stump'
            kind = 'resource'
        yield Feature(kind, label)


def read_features(sim, view):
    memory = getattr(sim.state, 'exterior_memory', None)
    registry = sim.world.registry
    if memory is not None:
        for x, y, _ in view.cells():
            row = memory.get((x,y,0))
            if row and (row.objects or row.resource or row.shell_key):
                seen = tuple(_cell(memory, row, registry))
                if seen:
                    view.features[x,y] = seen
    journal = getattr(sim.state, 'field_journal', None)
    if not journal:
        return
    known = set(sim.state.discovered_species)
    for species,x,y,minute in sorted(journal.sightings.values(), key=lambda s:-s[3]):
        if species not in known or view.terrain_at(x,y) is None:
            continue
        label = f'{_name(registry.species, species)} · last seen day {minute//1440+1}, {minute//60%24:02}:{minute%60:02}'
        view.features[x,y] = view.features.get((x,y), ()) + (Feature('animal', label),)
