"""Detached political survey, reported camps and warrant search areas."""
from __future__ import annotations

from dataclasses import dataclass

from worldseed.config import CHUNK_SIZE
from .region_blocks import region_coords


@dataclass(frozen=True, slots=True)
class Influence:
    faction_id: str
    label: str
    strength: int
    contested: bool

    @property
    def detail(self):
        return (self.label + (f' · {self.strength}% influence' if self.strength else '')
                + (' · Contested' if self.contested else ''))


def political_survey(sim, view):
    """Read existing transport/monument control for explored regions only.

    A town visit identifies its colours. It doesn't identify an otherwise
    unknown faction by name, its rivals, or undisclosed neighboring towns.
    """
    state = sim.state
    known = set(getattr(state, 'discovered_factions', ()))
    learned = getattr(state, 'learned_regions', {})
    control = getattr(state, 'territory_control', {})
    towns = {}
    for uid in getattr(state, 'visited_settlements', ()):
        town = state.settlements.get(uid)
        if town and getattr(town, 'faction_id', ''):
            towns[region_coords(town.x, town.y)] = town
    result = {}
    for region in {region_coords(k.x * CHUNK_SIZE, k.y * CHUNK_SIZE) for k in view.chunks}:
        token = f'{region[0]},{region[1]}'
        town = towns.get(region)
        report = learned.get(token, {}).get('faction_id')
        row = control.get(token)
        fid = row.controller_faction_id if row else report or getattr(town, 'faction_id', '')
        if not fid:
            # An unclaimed survey is positive evidence. An undisclosed
            # controller below must never be mislabeled as wilderness.
            if row is not None or token in learned:
                result[region] = Influence("", "Wilderness", 0, False)
            continue
        faction = getattr(state, 'factions', {}).get(fid)
        if faction and (fid == report or fid in known):
            label = faction.name
        elif town and town.faction_id == fid:
            label = town.name
        else:
            continue
        strength = row.control_strength if row else getattr(faction, 'influence_regions', {}).get(token, 0)
        result[region] = Influence(fid, label, strength, bool(row and row.contested))
    return result


def field_reports(sim, view):
    """Map only reported sites and search circles supplied by accepted warrants."""
    from .atlas import AtlasMarker
    from worldseed.systems.bounty_board import circles
    for uid, district in getattr(sim.state, 'frontier', {}).items():
        if not district.get('camp'):
            continue
        x, y = district['camp']
        if view.contains(x, y) and (district.get('camp_known') or district.get('member')
                                   or view.terrain_at(x, y) is not None):
            yield AtlasMarker('outlaws:' + uid, 'bandit_camp', district['name'], x, y,
                              detail='Bandit camp · Captain’s pavilion')
    for index, (x, y, radius, name) in enumerate(circles(sim)):
        if (view.left - radius <= x < view.left + view.span + radius and
                view.top - radius <= y < view.top + view.height + radius):
            marker = AtlasMarker(f'warrant:{index}:{x},{y}', 'bounty', name, x, y,
                                 detail=f'Search within {radius} cells of the reported position.')
            view.search_areas.append((x, y, radius))
            if view.contains(x, y):
                yield marker
