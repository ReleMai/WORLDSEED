"""Time the real retained controller and SDL panel without sleeping or advancing a world.

Run from the checkout being measured. The same script can target an older
baseline by running it via absolute path with that checkout as the cwd.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import cProfile
import math
import os
from pathlib import Path
import platform
import pstats
import statistics
import sys
from time import perf_counter
from types import SimpleNamespace

os.environ["SDL_VIDEODRIVER"] = os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
sys.path.insert(0, str(Path.cwd()))

from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.pygame_terminal import PygameTerminal


def fixture():
    registry = ContentRegistry.load(DATA_DIR)
    stock = {iid: 8 for iid in sorted(registry.items)[:96]}
    stock.update(dict.fromkeys(("core:stone", "core:stone_flake", "core:plant_cordage",
                                "core:hardwood_blank", "core:tool_handles"), 8))
    inventory = Inventory(stock)
    state = LivingWorldState(player_crafting_discovery_enabled=True)
    state.player_discovered_recipes = sorted(registry.recipes)[::2]
    state.player_discovered_items = sorted(stock)
    sim = SimpleNamespace(state=state, crafting=CraftingSystem(state, registry), player_pos=None,
                          building=SimpleNamespace(nearby_station_ids=lambda pos: set()))
    ctx = SimpleNamespace(registry=registry, sim=sim, player_id=1,
                          entities=SimpleNamespace(get=lambda pid, component: inventory))
    return ctx


class MeasuredTerminal(PygameTerminal):
    def present_feature_menu(self, *args, **kwargs):
        super().present_feature_menu(*args, **kwargs)
        self.frame = kwargs


def scenario(ctx, term):
    # Each time spans one input through its next complete draw, including
    # controller projection, retained widgets, and a dummy display flip.
    steps = iter((
        ("open recipes", "UI_WHEEL:3"),
        ("scroll", "UI_REDRAW"),
        ("unchanged draw", "UI_ACTION:batch:plus"),
        ("batch +1", "UI_ACTION:recipe_filter:missing"),
        ("filter missing", "UI_ACTION:tab:discovery"),
        ("open discovery", "UI_SELECT:0"),
        ("place sample", "ESC"),
    ))
    durations = {}
    def read():
        nonlocal start
        now = perf_counter()
        label, key = next(steps)
        durations[label] = (now-start)*1000
        data = term.frame["data"]
        if label == "scroll" and term.frame["page_start"] != 3:
            raise RuntimeError("Recipe list did not scroll")
        if label == "batch +1" and data["recipes"][data["selected_key"]]["batches"] != 2:
            raise RuntimeError("Selected recipe did not adjust to two batches")
        if label == "filter missing" and data["recipe_filter"] != "missing":
            raise RuntimeError("Filter did not change")
        if label == "place sample" and len(data["selected_items"]) != 1:
            raise RuntimeError("Sample did not enter experiment grid")
        start = perf_counter()
        return key

    term.read_key = read
    start = perf_counter()
    app._crafting_menu_graphical(ctx, term)
    if "place sample" not in durations:
        raise RuntimeError("Controller returned early")
    return durations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--profile", action="store_true", help="Profile one additional untimed run")
    args = parser.parse_args()
    if not 1 <= args.samples <= 200:
        parser.error("Choose 1 to 200 samples")
    ctx = fixture()
    term = MeasuredTerminal(1024, 720)
    term.enter()
    try:
        term.clock = SimpleNamespace(tick=lambda rate: None)
        term._floating_panels["crafting"] = dict(x=16, y=16, w=900, h=620)
        print(f"{platform.system()} {platform.machine()} Python {platform.python_version()} "
              f"pygame-ce {term.pg.version.ver} SDL dummy 900x620, no frame cap, 3 warmups")
        print(f"{len(ctx.sim.state.player_discovered_items)} stacks, "
              f"{len(ctx.sim.state.player_discovered_recipes)}/{len(ctx.registry.recipes)} learned")
        for _ in range(3):
            scenario(ctx, term)
        times = defaultdict(list)
        for _ in range(args.samples):
            for label, elapsed in scenario(ctx, term).items():
                times[label].append(elapsed)
        print(f"{args.samples} samples        median (ms)    p95 (ms)")
        for label, values in times.items():
            p95 = sorted(values)[math.ceil(len(values)*.95)-1]
            print(f"{label:20} {statistics.median(values):9.3f}   {p95:9.3f}")
        if args.profile:
            with cProfile.Profile() as profile:
                scenario(ctx, term)
            pstats.Stats(profile).strip_dirs().sort_stats("cumulative").print_stats(25)
    finally:
        term.restore()


if __name__ == "__main__":
    main()
