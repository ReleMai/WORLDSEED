"""Render arrow stacks from the original stone arrow and five PixelLab heads.

Run with python tools/bake_arrow_finishes.py after changing the base artwork.
Each stack needs its own PNG for the inventory, trade and recovery screens.
"""
from pathlib import Path
import sys

import pygame as pg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from worldseed.presentation.material_finishes import finish
from worldseed.systems.arrows import STACKS


ITEMS = ROOT / "worldseed/assets/sprites/items"
PRO = ROOT / "tools/art/arrows"


def render(source, head, tier):
    if source.get_size() != (64, 64):
        raise ValueError(f"Expected a 64px arrow: {head}")
    # The tips face NE. A matching band on the shaft still identifies a
    # heavily coated point at inventory scale. Keep the fletching intact.
    mask = pg.Surface((64, 64), pg.SRCALPHA)
    for x in range(64):
        for y in range(64):
            r, g, b, a = source.get_at((x, y))
            if not a:
                continue
            d = x - y
            if tier != 'stone' and (-13 <= d <= -8 or -5 <= d <= 2):
                mask.set_at((x, y), (r, g, b, a))
            elif d >= (18 if head == 'bodkin_arrow' else 23):
                if head == 'poisoned_arrow' and g > b + 18:
                    continue
                if head == 'flame_arrow' and (r > b + 20 or x < 43):
                    continue
                if head == 'tar_dipped_arrow' and (y > 14 or r < 48):
                    continue
                mask.set_at((x, y), (r, g, b, a))
    metal = finish(pg, mask, "arrow_head", tier)
    result = source.copy()
    for x in range(64):
        for y in range(64):
            if mask.get_at((x, y)).a:
                pixel = metal.get_at((x, y))
                if tier == "stone":
                    # Flecks in the flint distinguish it from the polished iron.
                    shade = (185, 211, 225, 241)[(7*x + 3*y) % 4]
                    pixel = tuple(c * shade // 255 for c in pixel[:3]) + (pixel.a,)
                result.set_at((x, y), pixel)
    return result


def main():
    for iid, (head, tier) in STACKS.items():
        if tier == "stone" and head == "arrow":
            continue
        source = pg.image.load((ITEMS if head == "arrow" else PRO) / f"{head}.png")
        pg.image.save(render(source, head, tier), ITEMS / f"{iid.removeprefix('core:')}.png")


if __name__ == "__main__":
    main()
