"""Turn a PixelLab Wanderer outfit ZIP into one registered WORLDSEED sheet.

By default the result has a standing row and eight Trail walk rows. Selecting
another clip produces only its motion rows. Omit --item to export the body.
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from PIL import Image

SPRITES = Path(__file__).resolve().parents[1] / "worldseed/assets/sprites/player_motion"
DIRECTIONS = ("south", "south-east", "east", "north-east", "north", "north-west", "west", "south-west")
WALK = {"male": "8b30595e-6816-4197-a2fc-f5caef3a15c9", "female": "308bd35e-351f-4084-be00-9204f3d8c9b0"}
CELL = 96


def _select(records, key, query):
    matches = [record for record in records
               if query == record[key] or query.casefold() == record["name"].casefold()]
    if len(matches) != 1:
        raise ValueError(f"Expected one match for {query!r}, found {len(matches)}. Use the exact {key}.")
    return matches[0]


def _read(archive, name):
    try:
        info = archive.getinfo(name)
    except KeyError:
        raise ValueError(f"Missing {name}") from None
    if info.file_size > 2_000_000:
        raise ValueError(f"Oversized entry {name}")
    return archive.read(info)


def _image(archive, name, size):
    with Image.open(BytesIO(_read(archive, name)), formats=("PNG",)) as image:
        if image.size != size or image.n_frames != 1 or not all(CELL <= n <= 512 for n in size):
            raise ValueError(f"Unexpected dimensions in {name}: {image.size}, expected {size}")
        rgba = image.convert("RGBA")
        if not rgba.getbbox():
            raise ValueError(f"Empty frame {name}")
        return rgba


def _cell(archive, path, size, item, reference, fit_tall):
    body = _image(archive, "bare/" + path, size)
    left, crown, right, sole = body.getbbox()
    x = (body.width - CELL) // 2
    y = sole - CELL
    if left < x or right > x + CELL:
        raise ValueError(f"Body would be clipped at {path}")
    box = x, min(y, crown), x + CELL, sole

    def fit(image):
        return image.crop(box).resize((CELL, CELL), Image.Resampling.NEAREST)

    bare = fit(body)
    if not bare.getbbox():
        raise ValueError(f"Body outside the game cell at {path}")
    if reference is not None and bare.tobytes() != reference.tobytes():
        raise ValueError(f"Wanderer body does not match the game's pose at {path}")
    if item is None:
        return bare
    layer = _image(archive, item["folder"] + "/" + path, size)
    # Original forester layers follow the body fit on 97–98 px strides.
    # Later walk garments use an unscaled crop aligned to those same soles.
    layer_box = box if fit_tall else (x, y, x + CELL, sole)
    left, top, right, bottom = layer.getbbox()
    if left < x or right > x + CELL or top < layer_box[1] or bottom > sole:
        raise ValueError(f"Layer would be clipped at {path}")
    result = fit(layer) if fit_tall else layer.crop(layer_box)
    if not result.getbbox():
        raise ValueError(f"Layer outside the game cell at {path}")
    return result


def build_sheet(source, sex, item=None, animation=None, *, fit_tall=False):
    """Check the original Wanderer registration before returning a complete RGBA plate."""
    with ZipFile(source) as archive, Image.open(SPRITES / f"{sex}_body.png") as master:
        data = json.loads(_read(archive, "outfit.json"))
        if len(data["directions"]) != 8 or set(data["directions"]) != set(DIRECTIONS):
            raise ValueError("Expected all eight Wanderer directions")
        if item is not None:
            item = _select(data["items"], "item_id", item)
        clip = _select(data["animations"], "animation_group_id", animation or WALK[sex])
        walk = clip["animation_group_id"] == WALK[sex]
        directions = clip["directions"]
        if set(directions) != set(DIRECTIONS):
            raise ValueError("Incomplete animation directions")
        count = directions["south"]["frames"]
        if type(count) is not int or not 2 <= count <= 40 or (walk and count != 8):
            raise ValueError(f"Unexpected frame count {count}")
        sheet = Image.new("RGBA", (8 * CELL, (count + int(walk)) * CELL))
        for col, direction in enumerate(DIRECTIONS):
            record = directions[direction]
            if record["frames"] != count:
                raise ValueError(f"Inconsistent frame count for {direction}")
            if item and item["item_id"] not in record["items_on"]:
                raise ValueError(f"{item['name']} has not been fitted to {clip['name']} facing {direction}")
            for row in range(count + 1):
                # Always compare the rotations, even for a new clip without an idle row.
                if row == 0:
                    path = f"rotations/{direction}.png"
                    frame = data["canvas"]
                else:
                    path = f"animations/{clip['folder']}/{direction}/frame_{row-1:03d}.png"
                    frame = clip["framing"][direction]
                x, y = col * CELL, row * CELL
                ref = master.crop((x, y, x + CELL, y + CELL)) if walk or not row else None
                size = frame["width"], frame["height"]
                cell = _cell(archive, path, size, item, ref, fit_tall or not walk)
                if walk or row:
                    sheet.paste(cell, (x, y if walk else y - CELL))
        return sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sex", required=True, choices=WALK)
    parser.add_argument("--item", help="One equipment name or item ID")
    parser.add_argument("--animation", help="Clip name or group ID, defaults to the approved Trail walk")
    parser.add_argument("--fit-tall", action="store_true",
                        help="Fit original forester clothing to tall walk frames like the body")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("Choose a .png destination")
    try:
        sheet = build_sheet(args.archive, args.sex, args.item, args.animation, fit_tall=args.fit_tall)
        sheet.save(args.output)
    except (BadZipFile, OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(f"Could not import outfit: {exc}")
    print(f"{args.output} ({sheet.width} x {sheet.height}, 8 directions)")


if __name__ == "__main__":
    main()
