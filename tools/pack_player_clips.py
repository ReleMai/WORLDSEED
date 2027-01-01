"""Pack both original PixelLab spritesheet ZIPs into WORLDSEED action atlases.

Use a staging directory for --output. The walk and sprint already have their
own equipment sheets, so only additional actions belong in these atlases.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

from PIL import Image

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.import_player_clips import CELL, DIRECTIONS, CharacterSheet
from tools.player_clip_masks import clothing_masks, run_masks
from worldseed.presentation.player_sprites import DUEL_CELL

DEFAULT_ACTIONS = Path(__file__).with_name("art") / "player_clips.json"
COLUMNS = 16
# A large prop can otherwise shrink the actor by a third on contact.
# Keep the full source clip in the gallery and use the rig for that facing.
MAX_GAME_SPAN = CELL * 5 // 4
# Some takes change grip or bake a shield onto the body. The fishing takes
# crop the line and float on the backswing. Keep the full atlas for review.
RIG_ONLY = {'shield_block', 'shield_bash', 'draw_weapon', 'sheathe', 'fish'}
# The axe disappears at the loop seam (male S, female W) or snaps between
# raised and extended poses without an intervening stroke (both E).
CHOP_RIG = {'male': ('0', '2'), 'female': ('2', '6')}


def read_actions(path):
    """Each entry names a game motion, PixelLab clip and preferred preview facing."""
    actions = {}
    for key, name, facing, *_ in json.loads(path.read_text(encoding="utf-8-sig")):
        if key in actions or not key or not name or type(facing) is not int or not 0 <= facing < 8:
            raise ValueError(f"Invalid or duplicate action {key!r}")
        actions[key] = (name, facing)
    return actions


def pack(source, sex, actions, *, partial=False, arena=None):
    """Pack action → direction index → [start, count] in row-major cell order."""
    packed = CharacterSheet(source, sex)
    available = {r["animation"].casefold() for r in packed.rows if r["type"] == "animation"}
    cells, index, audit = [], {}, {}
    for action, (name, preferred) in actions.items():
        if partial and name.casefold() not in available:
            continue
        group, rows = packed.clip(name)
        if not partial and DIRECTIONS[preferred] not in rows:
            raise ValueError(f"{sex} {name} lacks {DIRECTIONS[preferred]}")
        if (arena is not None and action in ("duel_swing", "duel_thrust", "duel_overhead")
                and "east" in rows):
            arena[action] = duel_strip(packed, rows["east"])
        index[action] = {}
        audit[action] = {"group": group, "label": name, "resized": {}}
        for col, direction in enumerate(DIRECTIONS):
            if direction not in rows:
                continue
            frames, span = packed.cells(rows[direction], fit_wide=True, action=action)
            if action == "saw" and direction == "south-east" and len(frames) == 8:
                # Both Wanderer takes start mid-return and end fully extended.
                # Spread the held backswing poses around the reversal of the cut.
                frames = [frames[i] for i in (2, 1, 5, 7, 6, 0, 4, 3)]
            if len({frame.tobytes() for frame in frames}) == 1:
                raise ValueError(f"{sex} {name} facing {direction} has no motion")
            if span > CELL:
                audit[action]["resized"][direction] = span
            index[action][str(col)] = [len(cells), len(frames)]
            cells.extend(frames)
    if not cells:
        raise ValueError(f"No {sex} actions matched")
    height = (len(cells) + COLUMNS - 1) // COLUMNS
    atlas = Image.new("RGBA", (COLUMNS * CELL, height * CELL))
    for i, frame in enumerate(cells):
        atlas.paste(frame, (i % COLUMNS * CELL, i // COLUMNS * CELL))
    return atlas, index, audit


def duel_strip(packed, row):
    """Keep original sword reach and body scale where the arena has room."""
    w, h = DUEL_CELL
    if row["frame_count"] != 12:
        raise ValueError("Expected twelve poses for the duel clock")
    strip = Image.new("RGBA", (12 * w, h))
    y = row["row"] * packed.height
    for i in range(12):
        x = i * packed.width
        raw = packed.image.crop((x, y, x + packed.width, y + packed.height))
        left, top, right, bottom = raw.getbbox()
        start = (packed.width - w) // 2
        if left < start or right > start + w or bottom - top > h:
            raise ValueError("Sword motion exceeds the duel canvas")
        strip.paste(raw.crop((start, bottom - h, start + w, bottom)), (i * w, 0))
    return strip


def write_duels(target, sex, strips):
    w, h = DUEL_CELL
    atlas = Image.new("RGBA", (12 * w, len(strips) * h))
    index = {}
    for i, (name, strip) in enumerate(strips.items()):
        atlas.paste(strip, (0, i * h))
        index[name] = {"east": (12 * i, 12)}
    atlas.save(target / f"{sex}_arena.png")
    for layer, mask in clothing_masks(atlas, index, DUEL_CELL).items():
        mask.save(target / f"{sex}_arena_{layer}.png")


def paired_clips(actions, result):
    """Read back only shared facings. Never mirror a tool or synthesize a second pose."""
    paired = {}
    for action, (name, preferred) in actions.items():
        shared = set.intersection(*(set(rows.get(action, {})) for _, rows, _ in result.values()))
        if not shared:
            continue
        direction = str(preferred) if str(preferred) in shared else min(shared)
        clips = []
        for atlas, index, _ in result.values():
            first, count = index[action][direction]
            frames = []
            for i in range(first, first + count):
                x, y = i % COLUMNS * CELL, i // COLUMNS * CELL
                frames.append(atlas.crop((x, y, x + CELL, y + CELL)))
            clips.append(frames)
        paired[action] = name, clips
    return paired


def preview(path, actions, result):
    from tools.preview_player_motion import GROUPS, _grove, export, pg

    scene = _grove(pg, False).subsurface((88, 26, 224, 128)).copy()
    for x in (56, 168):
        pg.draw.ellipse(scene, (33, 52, 42), (x - 21, 109, 42, 7))
    grove = Image.frombytes("RGB", scene.get_size(), pg.image.tobytes(scene, "RGB"))
    paired = paired_clips(actions, result)

    def frames(keys):
        for key in keys:
            label, clips = paired[key]
            count = max(map(len, clips))
            # Show short clips twice. Leave time to read each mobile caption.
            for i in range(count * (2 if count < 10 else 1)):
                image = grove.copy()
                for x, clip in zip((8, 120), clips):
                    sprite = clip[(i % count) * len(clip) // count]
                    image.paste(sprite, (x, 18), sprite)
                yield image, label, 100

    path.mkdir(parents=True, exist_ok=True)
    highlights = ("crouch", "duel_kick", "mine", "cast", "fish", "read", "mayor_count")
    for group, keys in {"Highlights": highlights, **GROUPS}.items():
        selected = [k for k in keys if k in paired]
        if selected:
            export(group, path / (group.lower().replace(" ", "-") + ".gif"), source=frames(selected))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("male", type=Path)
    parser.add_argument("female", type=Path)
    parser.add_argument("--actions", type=Path, default=DEFAULT_ACTIONS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preview", type=Path, help="Optional paired GIF directory")
    parser.add_argument("--audit", type=Path, help="Write source group IDs and resized spans for review")
    parser.add_argument("--partial", action="store_true", help="Allow actions absent from unfinished exports")
    args = parser.parse_args()
    try:
        actions = read_actions(args.actions)
        arena = {"male": {}, "female": {}}
        result = {sex: pack(getattr(args, sex), sex, actions, partial=args.partial, arena=arena[sex])
                  for sex in arena}
        target = args.output / "sprites/player_motion"
        target.mkdir(parents=True, exist_ok=True)
        manifest = {"version": 1, "columns": COLUMNS, "preview_only": {}}
        for sex, (atlas, index, audit) in result.items():
            if arena[sex]:
                write_duels(target, sex, arena[sex])
                manifest.setdefault("arena", {})[sex] = list(arena[sex])
            atlas.save(target / f"{sex}_clips.png")
            for layer, mask in clothing_masks(atlas, index).items():
                mask.save(target / f"{sex}_clips_{layer}.png")
            for layer, mask in run_masks(sex).items():
                mask.save(target / f"{sex}_run_{layer}.png")
            manifest[sex] = index
            manifest["preview_only"][sex] = {
                key: [str(DIRECTIONS.index(d)) for d, span in info["resized"].items()
                      if span > MAX_GAME_SPAN]
                for key, info in audit.items() if any(
                    span > MAX_GAME_SPAN for span in info["resized"].values())}
            for key in index:
                if key in RIG_ONLY:
                    manifest["preview_only"][sex][key] = list(index[key])
            if 'chop' in index:
                omitted = manifest['preview_only'][sex].get('chop', [])
                manifest['preview_only'][sex]['chop'] = [
                    col for col in index['chop'] if col in omitted or col in CHOP_RIG[sex]]
            count = sum(n for rows in index.values() for _, n in rows.values())
            print(f"{sex}: {len(index)} actions, {count} frames, {atlas.width} x {atlas.height}")
            if missing := actions.keys() - index.keys():
                print("Missing:", ", ".join(sorted(missing)))
            for key, info in audit.items():
                if info["resized"]:
                    print(f"  {key} fitted into {CELL}px from {info['resized']}")
        (args.output / "player_clips.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        if args.audit:
            audit = {sex: row[2] for sex, row in result.items()}
            args.audit.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
        if args.preview:
            preview(args.preview, actions, result)
    except (BadZipFile, OSError, KeyError, TypeError, ValueError) as exc:
        parser.error(f"Cannot pack clips: {exc}")


if __name__ == "__main__":
    main()
