#!/usr/bin/env python3
"""Render discovery/workshop empty and populated fixtures without advancing a world."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import sys
from types import SimpleNamespace

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.state import LivingWorldState
from worldseed.systems.workshops import WORKSHOP_PROFILES, profile_dict, recipes_for_station
from worldseed.ui.discovery import discovery_data
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.widgets import MenuRow
from tools.preview_item_browsers import crafting_fixture, inventory_fixture


def recipe_record(registry, recipe, ready=True):
    return {'id': recipe.id, 'name': recipe.name, 'minutes': recipe.minutes, 'skill': recipe.skill,
            'difficulty': recipe.difficulty, 'station': registry.structures[recipe.station].name if recipe.station else '',
            'description': recipe.description,
            'outputs': [{'id': key, 'name': registry.items[key].name, 'qty': qty} for key, qty in recipe.outputs.items()],
            'inputs': [{'id': key, 'name': registry.items[key].name, 'need': qty, 'have': qty if ready else 0}
                       for key, qty in recipe.inputs.items()],
            'ready': ready, 'missing': [] if ready else ['Additional carried materials are required.']}


def discovery_fixture(registry):
    _, inventory = inventory_fixture(registry)
    stock = {iid: row['count'] for iid, row in inventory['items'].items()}
    stock['core:brush'] = 8
    state = LivingWorldState(player_crafting_discovery_enabled=True)
    state.player_discovered_recipes = sorted({row.key for row in crafting_fixture(registry)[0]}
                                             | {'core:plant_cordage', 'core:reclaim_plant_fiber'})
    state.player_crafting_log = [{'recipe_id': 'core:plant_cordage', 'minute': 100, 'ingredients': ['core:brush']}]
    sim = SimpleNamespace(state=state, crafting=CraftingSystem(state, registry))
    data = discovery_data(sim, registry, Inventory(stock), ('core:brush', 'core:brush'), set(), '')
    items = data['items']
    keys = ['core:brush'] + [iid for iid in items if iid != 'core:brush']
    return [MenuRow(iid, items[iid]['name']) for iid in keys], data


def workshop_fixture(registry):
    profiles = [profile_dict(profile) for profile in WORKSHOP_PROFILES.values()]
    profile = profiles[0]
    recipes = {recipe.id: recipe_record(registry, recipe, index % 3 != 0)
               for index, recipe in enumerate(recipes_for_station(registry, profile['station_id']))}
    rows = [MenuRow(key, recipe['name']) for key, recipe in recipes.items()]
    first_ready = next((row.key for row in rows if recipes[row.key]['ready']), rows[0].key)
    return rows, {'recipes': recipes, 'known_count': len(rows), 'locked_count': 0,
                  'profile': profile, 'station_id': profile['station_id'], 'station_page': 0,
                  'stations': profiles, 'selected_key': first_ready}


def render_previews(output):
    registry = ContentRegistry.load(DATA_DIR)
    output.mkdir(parents=True, exist_ok=True)
    for label, (width, height) in (('minimum', (740, 500)), ('standard', (900, 620))):
        for presentation, fixture in (('discovery_pot', discovery_fixture), ('workshop_station', workshop_fixture)):
            for state in ('empty', 'populated'):
                term = PygameTerminal(width + 32, height + 32)
                term.enter()
                try:
                    term.screen.fill((10, 17, 19))
                    term._floating_panels['crafting'] = {'x': 16, 'y': 16, 'w': width, 'h': height}
                    rows, data = fixture(registry) if state == 'populated' else ([], {})
                    capacity = term.menu_page_size(presentation)
                    term.present_feature_menu(presentation, presentation, rows[:capacity], 0, total=len(rows), data=data)
                    target = output / f'{presentation}-{state}-{label}.png'
                    term.pg.image.save(term.screen, str(target))
                    print(target)
                finally:
                    term.restore()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('artifacts/workbench-preview'))
    render_previews(parser.parse_args().output)
