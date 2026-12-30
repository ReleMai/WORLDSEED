"""PixelLab growth sheet. The first three variant numbers belong to older memories."""
from functools import lru_cache
from pathlib import Path

from worldseed.systems.cultivation import growth_stage

SHEET = Path(__file__).resolve().parents[1] / "assets" / "atlases" / "crop_growth.png"
CROPS = ("core:wheat", "core:turnip", "core:barley", "core:beans", "core:cabbage",
         "core:carrot", "core:onion", "core:flax", "core:corn", "core:pumpkin")
FIRST_STAGE = 3
SIZE = 32
TILE_SCALE = .80


def art_variant(registry, plot):
    crop = getattr(registry, "crops", {}).get(plot.crop_id)
    if crop is None or plot.crop_id not in CROPS:
        return 2 if plot.mature else int(plot.growth >= 45)
    return FIRST_STAGE + growth_stage(crop, plot)


@lru_cache(maxsize=1)
def _sheet(pg):
    return pg.image.load(str(SHEET))


def sprite(pg, crop_id, variant):
    return _sheet(pg).subsurface(((variant - FIRST_STAGE) * SIZE, CROPS.index(crop_id) * SIZE, SIZE, SIZE))


def crop_source(materials, row):
    def load():
        pg = materials.pg
        frame = sprite(pg, row.content_id, row.variant)
        return (f'crop:{row.content_id}:{row.variant}', 1, pg.image.tobytes(frame, 'RGBA'), SIZE, SIZE)
    return materials._read(('crop', row.content_id, row.variant), load)
