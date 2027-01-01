"""Extract dyeable fabric from the bare Wanderer artwork at import time.

The masks retain the original RGBA pixels. The renderer uses reference
brightness 185 for linen, 80 for trousers and 90 for footwear.
"""
from __future__ import annotations

from PIL import Image

from tools.import_player_outfit import CELL, SPRITES


def run_masks(sex):
    """The eight-direction sprint already ships as its own phase-major sheet."""
    with Image.open(SPRITES / f"{sex}_run_body.png") as image:
        if image.size != (CELL * 8, CELL * 8):
            raise ValueError(f"Unexpected {sex} run dimensions")
        return clothing_masks(image.convert("RGBA"), {"sprint": {"all": (0, 64)}})


def _fabric(r, g, b):
    # The Wanderers share low-saturation warm linen, charcoal and brown
    # leather ramps. Their highlighted skin is redder than the fabric.
    if 112 <= r <= 230 and 5 <= r - g <= 24 and 5 <= g - b <= 34:
        return "tunic"
    if 55 <= r <= 111 and 3 <= r - g <= 16 and -8 <= g - b <= 10:
        return "breeches"
    if 55 <= r <= 158 and 15 <= r - g <= 47 and -4 <= g - b <= 31:
        return "boots"


def _patches(points, minimum):
    """Discard isolated similar-colored detail on skin, hair and outlines."""
    while points:
        patch = [points.pop()]
        for x, y in patch:
            for i in range(x - 1, x + 2):
                for j in range(y - 1, y + 2):
                    if (i, j) in points:
                        points.remove((i, j))
                        patch.append((i, j))
        if len(patch) >= minimum:
            yield patch


def clothing_masks(atlas, index, cell=(CELL, CELL)):
    """Partition the occupied cells only. Keep padding and unpainted areas clear."""
    masks = {key: Image.new("RGBA", atlas.size) for key in ("tunic", "breeches", "boots")}
    outputs = {key: mask.load() for key, mask in masks.items()}
    source = atlas.load()
    w, h = cell
    columns = atlas.width // w
    for action, rows in index.items():
        for first, count in rows.values():
            for i in range(first, first + count):
                x0, y0 = i % columns * w, i // columns * h
                left, top, right, bottom = atlas.crop((x0, y0, x0 + w, y0 + h)).getbbox()
                height = bottom - top
                # Once a body rolls onto the ground, the belt no longer
                # separates the shirt and trousers along the vertical axis.
                sideways = (action in ("die", "lie_down", "wake", "rise", "crawl")
                            and right - left > height)
                candidates = {key: set() for key in masks}
                for y in range(top, bottom):
                    depth = (y - top) / height
                    for x in range(left, right):
                        r, g, b, alpha = source[x0 + x, y0 + y]
                        if not alpha:
                            continue
                        part = _fabric(r, g, b)
                        if part == "tunic" and (sideways or .11 <= depth <= .72) and abs(x - w // 2) <= 26:
                            candidates[part].add((x, y))
                        elif part == "breeches" and (depth >= .39 or (sideways and abs(x - w // 2) < 24)):
                            candidates[part].add((x, y))
                        elif part == "boots" and (depth >= .72 or (
                                action == "duel_kick" and x >= 73 and depth > .33)):
                            candidates[part].add((x, y))
                for part, points in candidates.items():
                    for patch in _patches(points, 20 if part == "breeches" else 6):
                        for x, y in patch:
                            outputs[part][x0 + x, y0 + y] = source[x0 + x, y0 + y]
    return masks
