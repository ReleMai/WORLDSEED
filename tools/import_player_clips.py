"""Import bare Wanderer clips from a packed PixelLab spritesheet ZIP.

The approved Trail walk includes its standing row. Other clips start at phase
zero. Use import_player_outfit.py for separately fitted equipment layers.
"""
from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from PIL import Image

if __package__:
    from .import_player_outfit import CELL, DIRECTIONS, SPRITES, WALK
else:
    from import_player_outfit import CELL, DIRECTIONS, SPRITES, WALK

WANDERER = {"male": "ac98c936-c18c-4055-bb23-a52536b943a8", "female": "1ff4f8d8-3847-4f2a-9640-1f65d403dd21"}


# A custom first pose adds a transparent gutter to every cell in the ZIP,
# including unrelated rows. Bound the decoded RGBA allocation at 576 MiB.
MAX_SHEET_PIXELS = 144 * 1024 * 1024

# In these actions a moving implement, poured liquid or effect can be below
# the boots. Gaits, falls and swimming deliberately change their support.
PLANTED = frozenset({
    "fish", "spear", "handfish", "net", "chop", "mine", "till", "build", "craft",
    "salvage", "water", "water_livestock", "feed_livestock", "milk", "smelt",
    "plane", "weave", "saw", "pump", "grind", "duel_overhead", "duel_swing",
    "duel_thrust", "duel_shot", "parry", "axe_swing", "knife_stab", "spear_thrust",
    "finishing_blow", "training_swing",
})
BENCH = frozenset({"saw", "plane", "weave"})


def stationary_camera(frames, action, center, standing):
    """One crop for the entire take. Ignore overhanging line and impact debris."""
    bounds = [frame.getbbox() for frame, _, _ in frames]
    low = min(b[3] for b in bounds)
    # A fixed bench stands on the near side of the worker. Keep its legs.
    floor = low if action in BENCH else min(low, standing)
    left, right = min(b[0] for b in bounds), max(b[2] for b in bounds)
    # Allow a small constant bias toward the tool, never a pan during the stroke.
    shift = max(-10, min(10, (left + right) // 2 - center))
    extent = max(right-center-shift, center+shift-left)
    span = max(CELL, floor-min(b[1] for b in bounds), 2*extent)
    if action == "fish":
        # A line can unspool all the way outside the tile. Let it leave
        # the shot instead of shrinking the person to fit the whole line.
        span = min(span, CELL + 10)
    return center + shift - span // 2, floor, span


def _layout(archive, sex):
    layouts = [entry for entry in archive.infolist() if entry.filename.endswith(".json")]
    if len(layouts) != 1 or layouts[0].file_size > 2_000_000:
        raise ValueError("Expected one spritesheet layout JSON")
    data = json.loads(archive.read(layouts[0]))
    if data["character"]["id"] != WANDERER[sex]:
        raise ValueError(f"Expected the original {sex} Wanderer")
    layout = data["spritesheet"]
    rows, columns = layout["rows"], layout["columns"]
    width, height = (layout["cell_size"][axis] for axis in ("width", "height"))
    if layout["pivot"] != "cell-center" or not all(
            type(n) is int and CELL <= n <= 512 for n in (width, height)):
        raise ValueError("Expected centered PixelLab cells")
    if (type(columns) is not int or not 8 <= columns <= 40
            or sorted(r["row"] for r in rows) != list(range(len(rows)))):
        raise ValueError("Invalid column count or duplicate/missing row")
    size = columns * width, len(rows) * height
    if size != (layout["sheet_size"]["width"], layout["sheet_size"]["height"]) or size[0] * size[1] > MAX_SHEET_PIXELS:
        raise ValueError("Unexpected sheet dimensions")
    with archive.open(layout["path"]) as source:
        # Verify the actual header against our bounded layout before decoding.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(source, formats=("PNG",))
        if image.size != size or image.n_frames != 1:
            raise ValueError("PNG does not match the spritesheet layout")
        image.load()
        rgba = image if image.mode == "RGBA" else image.convert("RGBA")
        return rgba, rows, width, height


def _frames(rows, query, directions=()):
    animations = [row for row in rows if row["type"] == "animation"]
    groups = {row["animation_group_id"] for row in animations
              if query == row["animation_group_id"] or query.casefold() == row["animation"].casefold()}
    if len(groups) != 1:
        raise ValueError(f"Expected one animation matching {query!r}. Check its group ID.")
    group = groups.pop()
    selected = [row for row in animations if row["animation_group_id"] == group]
    by_direction = {r["direction"]: r for r in selected}
    if (len(by_direction) != len(selected) or not set(directions) <= by_direction.keys()
            or not by_direction.keys() <= set(DIRECTIONS)):
        raise ValueError(f"Duplicate or missing directions in {query!r}")
    return group, by_direction


class CharacterSheet:
    """Decode the source once, even when importing every action."""

    def __init__(self, source, sex):
        with ZipFile(source) as archive:
            self.image, self.rows, self.width, self.height = _layout(archive, sex)
        rotations = [r for r in self.rows if r["type"] == "rotations"]
        if (len(rotations) != 1 or rotations[0]["frame_count"] != 8
                or sorted(rotations[0]["directions"]) != sorted(DIRECTIONS)):
            raise ValueError("Expected all eight rotations")
        self.sex = sex
        with Image.open(SPRITES / f"{sex}_body.png") as master:
            self.master = master.convert("RGBA")
        idle, _ = self.cells(rotations[0])
        y = rotations[0]["row"] * self.height
        self.soles = {
            direction: self.image.crop((i*self.width, y, (i+1)*self.width, y+self.height)).getbbox()[3]
            for i, direction in enumerate(rotations[0]["directions"])
        }
        self.idle = dict(zip(rotations[0]["directions"], idle))
        for direction, frame in self.idle.items():
            self.check_pose(direction, 0, frame)

    def check_pose(self, direction, row, frame):
        x, y = DIRECTIONS.index(direction) * CELL, row * CELL
        if frame.tobytes() != self.master.crop((x, y, x + CELL, y + CELL)).tobytes():
            raise ValueError(f"Unrecognized bare {self.sex} Wanderer at {direction}, row {row}")

    def clip(self, query, directions=()):
        return _frames(self.rows, query, directions)

    def cells(self, row, *, fit_wide=False, action=None):
        count = row["frame_count"]
        if type(count) is not int or not 2 <= count <= self.image.width // self.width:
            raise ValueError("Invalid frame count")
        center = self.width // 2
        span = CELL
        frames = []
        for phase in range(count):
            x, y = phase * self.width, row["row"] * self.height
            frame = self.image.crop((x, y, x + self.width, y + self.height))
            bounds = frame.getbbox()
            if not bounds:
                raise ValueError(f"Empty frame in row {row['row']}, column {phase}")
            left, crown, right, sole = bounds
            # Use a single pivot and scale per facing. Fitting each pose separately
            # would make the body shrink as the weapon extends.
            span = max(span, 2 * (center - left), 2 * (right - center))
            if span > CELL and not fit_wide:
                raise ValueError(f"Clipped frame in row {row['row']}, column {phase}")
            frames.append((frame, crown, sole))
        if fit_wide:
            span = max(span, max(sole - crown for _, crown, sole in frames))
        start = center - span // 2
        floor = None
        if fit_wide and action in PLANTED:
            start, floor, span = stationary_camera(frames, action, center, self.soles[row["direction"]])
        result = []
        for frame, crown, sole in frames:
            bottom = floor if floor is not None else sole
            box = start, bottom - span, start + span, bottom
            cell = frame.crop(box).resize((CELL, CELL), Image.Resampling.NEAREST)
            if not cell.getbbox():
                raise ValueError(f"Lost all visible art in row {row['row']}")
            # A one-pixel toe may fall between nearest-neighbor samples.
            gap = CELL - cell.getbbox()[3]
            if gap:
                cell = cell.crop((0, -gap, CELL, CELL - gap))
            result.append(cell)
        return result, span


def build_sheet(source, sex, animation=None, direction=None):
    """Transpose per-direction source rows into the game's per-phase rows."""
    packed = CharacterSheet(source, sex)
    directions = (direction,) if direction else DIRECTIONS
    group, clips = packed.clip(animation or WALK[sex], directions)
    walk = group == WALK[sex]
    count = clips[directions[0]]["frame_count"]
    if (type(count) is not int or not 2 <= count <= 40
            or (walk and count != 8) or any(clips[d]["frame_count"] != count for d in directions)):
        raise ValueError("Invalid or inconsistent frame count")
    sheet = Image.new("RGBA", (CELL * len(directions), CELL * (count + int(walk))))
    for col, facing in enumerate(directions):
        frames, _ = packed.cells(clips[facing])
        if walk:
            frames.insert(0, packed.idle[facing])
        for row, frame in enumerate(frames):
            if walk:
                packed.check_pose(facing, row, frame)
            sheet.paste(frame, (col * CELL, row * CELL))
    return sheet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sex", required=True, choices=WANDERER)
    parser.add_argument("--animation", help="Animation name or group ID, defaults to Trail walk")
    parser.add_argument("--direction", choices=DIRECTIONS, help="Export just this direction as one column")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("Choose a .png destination")
    try:
        sheet = build_sheet(args.archive, args.sex, args.animation, args.direction)
        sheet.save(args.output)
    except (BadZipFile, OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"Could not import clip: {exc}")
    print(f"{args.output} ({sheet.width} x {sheet.height})")


if __name__ == "__main__":
    main()
