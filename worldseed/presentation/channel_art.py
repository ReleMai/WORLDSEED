"""Clip the PixelLab trench into connected east, south, west and north branches."""
from functools import lru_cache


@lru_cache(maxsize=32)
def surface(pg, variant):
    from .exchange_art import furrow
    horizontal = furrow(pg, bool(variant & 16))
    vertical = pg.transform.rotate(horizontal, -90)
    tile = pg.Surface((32, 32), pg.SRCALPHA)
    for bit, strip, region in (
        (1, horizontal, (14, 0, 18, 32)), (2, vertical, (0, 14, 32, 18)),
        (4, horizontal, (0, 0, 18, 32)), (8, vertical, (0, 0, 32, 18)),
    ):
        if variant & bit:
            tile.blit(strip, region[:2], region)
    return tile


def source(materials, variant):
    def build():
        pg = materials.pg
        sprite = surface(pg, variant)
        return f'channel:{variant}', 1, pg.image.tobytes(sprite, 'RGBA'), 32, 32
    return materials._read(('channel', variant), build)
