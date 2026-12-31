"""Pack the five PixelLab prop sheets into WORLDSEED's transparent fixture catalog."""
from pathlib import Path

import pygame as pg

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/art/furniture"
OUT = ROOT / "worldseed/assets/sprites/interiors/guild"
# The bed feet on sheet four extend three pixels beyond the nominal half-sheet.
# Keep both feet and do not attach the extra pixels to the adjacent lamp.
SHEETS = (
    ("tavern_counter feast_table keg_cradle dice_table", 92, ((71, 72, 72), (73, 74, 74))),
    ("votive_altar hay_manger ironbound_coffer buoy_rack", 92, ((78, 78, 78), (81, 81, 81))),
    ("rope_winch high_back_chair canopy_bed cupboard", 92, ((100, 100, 99),)),
    ("linen_cot_bed lamp_stand straw_pallet washbasin", 100, ()),
    ("padded_armchair bench small_table stool", 92, ()),
)


def export():
    OUT.mkdir(exist_ok=True, parents=True)
    for number, (names, split, matte) in enumerate(SHEETS, 1):
        sheet = pg.image.load(SOURCE / f"guild_{number}.png")
        if sheet.get_size() != (184, 184):
            raise ValueError(f"Unexpected dimensions for sheet {number}")
        # Flat opaque grey cast shadows clash with local light and floor tint.
        # WORLDSEED renders its own contact shadows in world space.
        pixels = pg.PixelArray(sheet)
        for color in matte:
            pixels.replace(color, (0, 0, 0, 0))
        pixels.close()
        for i, name in enumerate(names.split()):
            x, y = split * (i % 2), 92 * (i // 2)
            cell = sheet.subsurface(x, y, 184 - x if x else split, 92)
            bounds = cell.get_bounding_rect()
            if not bounds:
                raise ValueError(f"Missing artwork for {name}")
            cutout = pg.Surface((bounds.w + 2, bounds.h + 2), pg.SRCALPHA)
            cutout.blit(cell, (1, 1), bounds)
            pg.image.save(cutout, OUT / (name + ".png"))


if __name__ == "__main__":
    export()
