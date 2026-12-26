"""Render timed workbench frames with the real two-brush experiment and no world."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.discovery import discovery_data
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.widgets import MenuRow


def render_frames(output: Path):
    registry = ContentRegistry.load(DATA_DIR)
    state = LivingWorldState(player_crafting_discovery_enabled=True)
    crafting = CraftingSystem(state, registry)
    sim = SimpleNamespace(crafting=crafting, state=state)
    inventory = Inventory({'core:brush': 6, 'core:stone': 3, 'core:bark': 1, 'core:wood': 2})
    crafting.sync_discoveries(inventory)
    samples = ('core:brush', 'core:brush')
    output.mkdir(parents=True, exist_ok=True)
    term = PygameTerminal(932, 652)
    term.enter()
    try:
        term.screen.fill((10, 17, 19))
        term._floating_panels['crafting'] = dict(x=16, y=16, w=900, h=620)

        def capture(name, ms, staged):
            data = discovery_data(sim, registry, inventory, staged, set(), '')
            rows = [MenuRow(key, item['name']) for key, item in data['items'].items()]
            index = next(i for i, row in enumerate(rows) if row.key == samples[0])
            with patch.object(term.pg.time, 'get_ticks', return_value=ms):
                term.present_feature_menu('discovery_pot', 'Discovery', rows, index, data=data)
            target = output / f'{name}-{ms:03}ms.png'
            term.pg.image.save(term.screen, str(target))
            print(target)

        term.animate_discovery_placement(samples[1], 1)
        capture('place', 0, samples)
        ok, message, _ = crafting.combine_in_pot(samples, inventory, b'cordage-test')
        if not ok:
            raise RuntimeError(message)
        term.animate_discovery_pot(samples, registry.recipes[state.player_discovered_recipes[0]].name)
        for ms in (0, 52, 156, 220, 260):
            capture('reveal', ms, ())
    finally:
        term.restore()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('artifacts/workbench-motion'))
    render_frames(parser.parse_args().output)
