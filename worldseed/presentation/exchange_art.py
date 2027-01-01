"""Cropped views of the shared PixelLab market and field sheet."""
from functools import lru_cache
from pathlib import Path

SHEET = Path(__file__).resolve().parents[1] / "assets" / "atlases" / "market_wards.png"


@lru_cache(maxsize=1)
def _atlas(pg):
    return pg.image.load(str(SHEET))


def stall(pg, style=0):
    if 4 <= style <= 6:
        from .regional_art import STYLES, plate
        return pg.transform.scale(plate(pg, STYLES[style-4], 3), (96,96))
    return _atlas(pg).subsurface((48 * (style % 4), 0, 48, 48))


def furrow(pg, wet):
    return _atlas(pg).subsurface((32 * int(bool(wet)), 128, 32, 32))


@lru_cache(maxsize=96)
def _brocade(pg, style, stride, back, size):
    atlas = _atlas(pg)
    cut = atlas.subsurface((32 * style, 48 + 40 * stride, 32, 40))
    if back:
        cut = cut.copy()
        cut.blit(atlas, (0, 0), (128 + 32 * (style % 2), 48 + 40 * (style // 2), 32, 26))
    return pg.transform.scale(cut, size)


def jacket(rig, at, width, hem):
    # Use the live actor's gait, facing, crouch and spine. Hands, carried
    # packs and belts are composited by the normal joint rig afterwards.
    stride = int(rig.moving and rig.swing > 0)
    style = sum(rig.look.tunic) % 4
    size = 2 * width + 2, 28 + hem
    silk = _brocade(rig.pg, style, stride, rig.y < 0, size)
    for y in range(size[1]):
        x, top = at(0, y)
        rig.image.blit(silk, (x - width - 1, top), (0, y, size[0], 1))
