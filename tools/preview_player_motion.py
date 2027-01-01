"""Export mobile GIFs from the live character renderer, without opening a save."""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace

import pygame as pg
from PIL import Image, ImageDraw, ImageFont

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from worldseed.config import PACKAGE_ROOT
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.fall_motion import SECONDS as FALLS
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.duel_scene import _grove
from worldseed.presentation.local_motion import STRIKE_SECONDS
from worldseed.presentation.player_clips import TOOLS as IMPLEMENTS, WEAPONS
from worldseed.presentation.player_sprites import BOOT, DIRECTIONS, KIT
from worldseed.presentation.work_motion import CYCLES
from worldseed.systems.appearance import default_appearance, starting_appearance, starting_gear
from worldseed.ui.road_paintings import RoadPainting


GROUPS = {
    "Movement": {
        "idle": "Stand", "walk": "Walk", "sprint": "Sprint", "crouch": "Crouch",
        "stalk": "Stalk", "swim": "Swim", "carry": "Carry",
    },
    "Combat": {
        "guard": "Guard", "aim": "Aim", "strike": "Strike", "training_swing": "Practice swing",
        "duel_jab": "Jab", "duel_kick": "Kick", "duel_swing": "Swing", "duel_thrust": "Thrust",
        "duel_overhead": "Overhead blow", "duel_shot": "Bow shot", "duel_evade": "Evade",
        "duel_hit": "Take a hit", "cast": "Cast a spell",
    },
    "Craft": {
        "chop": "Chop", "mine": "Mine", "build": "Build", "craft": "Forge",
        "handcraft": "Craft by hand", "salvage": "Salvage", "work": "Work",
        "cut": "Cut", "cook": "Cook",
    },
    "Field": {
        "gather": "Gather", "till": "Till", "plant": "Plant", "water": "Water",
        "fish": "Rod fishing", "spear": "Spear fishing", "net": "Cast a net", "handfish": "Hand fishing",
    },
    "Daily life": {
        "search": "Search", "talk": "Talk", "read": "Read", "eat": "Eat", "drink": "Drink",
        "treat": "Treat a wound", "wait": "Wait", "rest": "Rest", "sleep": "Sleep",
        "downed": "Downed", "dead": "Dead",
    },
    "Civic": {"mayor_write": "Mayor writing", "mayor_count": "Mayor counting"},
    "Recovery": {
        "die": "Fall in battle",
        "rise": "Get back up",
        "collapse": "Lose consciousness",
        "limp": "Injured walk",
        "crawl": "Crawl",
        "bleed": "Hold wound",
        "shiver": "Shiver",
        "lie_down": "Lie down to sleep",
        "wake": "Wake up",
        "stagger": "Stumble",
    },
    "Husbandry": {
        "tend_livestock": "Brush livestock",
        "feed_livestock": "Offer feed",
        "water_livestock": "Fill trough",
        "lead_livestock": "Lead with halter",
        "milk": "Milk by hand",
        "shear": "Shear wool",
    },
    "Workshop": {
        "saw": "Saw timber",
        "plane": "Plane a board",
        "weave": "Weave cloth",
        "sew": "Stitch cloth",
        "tan": "Scrape hide",
        "grind": "Grind grain",
        "smelt": "Pour hot metal",
        "brew": "Brew ale",
        "pump": "Work the pump",
        "survey": "Survey rock",
        "bandage": "Dress wound",
    },
    "Community": {
        "pray": "Kneel in prayer",
        "kneel": "Kneel down",
        "sit": "Sit to rest",
        "write": "Write a note",
        "trade": "Offer payment",
        "mourn": "Mourn a loss",
        "warm": "Warm hands",
        "eat_meal": "Eat from bowl",
        "wave": "Greet",
        "handshake": "Shake hands",
        "beg": "Plead",
        "cheer": "Celebrate",
    },
    "Arms": {
        "shield_bash": "Shield bash",
        "shield_block": "Raise shield",
        "parry": "Parry blade",
        "brace": "Brace for impact",
        "dodge": "Dodge",
        "draw_weapon": "Draw sword",
        "sheathe": "Sheathe sword",
        "axe_swing": "Axe strike",
        "spear_thrust": "Spear thrust",
        "knife_stab": "Knife thrust",
        "finishing_blow": "Finishing blow",
    },
}

HELD = {"idle", "sleep", "downed", "dead"}
# Locomotion advances by distance in play. Sample one stride at a readable pace.
GAIT = {"walk": .72, "limp": 1.08, "sprint": .48, "crouch": .96, "stalk": .96,
        "guard": .96, "aim": .96, **FALLS}
NEW_GROUPS = ("Recovery", "Husbandry", "Workshop", "Community", "Arms")
SAMPLES = {
    "Casting": (("fish", "Reed rod", 2, "Hearthside"), ("fish", "Jointed rod", 1, "Forester kit")),
    "Woodshop": (("saw", "Sawing", 1, "Forester kit"), ("plane", "Planing", 1, "Forester kit"),
                 ("weave", "Weaving", 1, "Forester kit")),
    "Benches": (("saw", "Sawing", 2, "Hearthside"), ("plane", "Planing", 2, "Hearthside"),
                ("weave", "Weaving", 2, "Hearthside")),
    "Shield": (("shield_block", "Round shield", 0, "Sword and shield"),
               ("shield_bash", "Shield bash", 2, "Sword and shield"),
               ("parry", "Tower shield", 1, "Tower shield"),
               ("duel_thrust", "Sword thrust", 2, "Tower shield")),
    "Swordplay": (("duel_swing", "Side cut", 2, "Sword and shield"),
                  ("duel_overhead", "Overhead cut", 1, "Sword and shield"),
                  ("duel_thrust", "Lunge", 6, "Sword and shield"),
                  ("duel_evade", "Evade", 2, "Watch")),
    "Sparring": (("duel_jab", "Jab", 2, "Hearthside"), ("duel_kick", "Kick", 2, "Hearthside"),
                 ("duel_evade", "Evade", 2, "Hearthside"), ("duel_hit", "Take a hit", 2, "Hearthside")),
    "Reactions": (("wave", "Introduction", 0, "Hearthside"), ("handshake", "Joining up", 1, "Hearthside"),
                  ("beg", "Yielding", 0, "Hearthside"), ("cheer", "Dice win", 0, "Hearthside")),
    "Harvest": (("mine", "Mining", 2, "Forester kit"), ("chop", "Chopping", 0, "Forester kit"),
                ("fish", "Rod fishing", 2, "Hearthside"), ("spear", "Spear fishing", 1, "Hearthside")),
    "Falls": (("collapse", "Knocked out", 1, "Watch"), ("downed", "Unconscious", 1, "Watch"),
              ("rise", "Recovery", 1, "Watch"), ("die", "Fatal fall", 2, "Watch"),
              ("dead", "At rest", 2, "Watch")),
    "Devotion": (("pray", "Prayer", 0, "Hearthside"), ("mourn", "Mourning", 0, "Hearthside")),
}
FORESTER = {slot: item for slot, (_, item) in KIT.items() if slot != "head"}
FORESTER.update(left_foot=BOOT, right_foot=BOOT)
STARTERS = {"Hearthside": "village", "Forester kit": "wilderness", "Watch": "capital"}
OUTFITS = {
    "Leather": FORESTER,
    "Civic doublet": dict(FORESTER, body="core:alder_robe"),
    "Quilted jerkin": dict(FORESTER, body="core:quilted_jerkin"),
    "Trail run": {"body": "core:quilted_jerkin"},
    "Forester": dict(FORESTER, head=KIT["head"][1]),
    "Winter coat": dict(FORESTER, body="core:pasture_winter_coat"),
    "Watch mail": dict(FORESTER, body="core:watch_mail", head="core:iron_helmet"),
    "Resident": {},
    "Dune mail": {"body": "core:watch_mail"},
}


def cycle(action):
    """Return the source phases and the duration of one cycle in seconds."""
    if action in HELD:
        return (-1,), 1.20
    if action.startswith("duel_"):
        return range(12), 12 / (32 if action == "duel_overhead" else 40)
    if action == "strike":
        return range(8), STRIKE_SECONDS
    return range(8), GAIT[action] if action in GAIT else CYCLES[action]


def sprite(sex, pose, outfit):
    if outfit in ("Sword and shield", "Tower shield"):
        shield = "core:steel_tower_shield" if outfit == "Tower shield" else "core:wood_round_shield"
        gear = dict(starting_gear("capital"), hand="core:iron_sword", offhand=shield)
        return model_surface(pg, replace(custom_look(sex, starting_appearance("capital"), gear), pose=pose))
    if origin := STARTERS.get(outfit):
        gear = starting_gear(origin)
        if hand := pose.implement or WEAPONS.get(pose.action):
            gear["hand"] = hand
        look = custom_look(sex, starting_appearance(origin), gear)
        return model_surface(pg, replace(look, pose=pose))
    gear = OUTFITS[outfit].copy()
    if pose.action in ("aim", "duel_shot"):
        gear["hand"] = "core:short_bow"
    if pose.action in ("guard", "strike", "duel_swing", "duel_thrust", "duel_overhead", "training_swing"):
        gear["hand"] = "core:iron_sword"
    if pose.action == "guard":
        gear["offhand"] = "core:wood_round_shield"
    look = custom_look(sex, default_appearance(), gear)
    if outfit in ("Resident", "Dune mail"):
        look = replace(look, player=False, resident=True, dune_mail=outfit == "Dune mail")
    return model_surface(pg, replace(look, pose=pose))


def clips(group):
    if group in SAMPLES:
        yield from SAMPLES[group]
        return
    if group in NEW_GROUPS:
        from tools.pack_player_clips import DEFAULT_ACTIONS, read_actions
        actions = read_actions(DEFAULT_ACTIONS)
        for action, label in GROUPS[group].items():
            outfit = {"Recovery": "Watch", "Workshop": "Forester kit", "Arms": "Watch"}.get(group, "Hearthside")
            if action in ("shield_block", "shield_bash", "parry", "brace", "dodge"):
                outfit = "Sword and shield"
            yield action, label, actions[action][1], outfit
        return
    if group == "Thrust":
        yield "guard", "Sword and shield", 0, "Sword and shield"
        yield "duel_thrust", "Thrust   /   Side", 2, "Sword and shield"
        yield "duel_thrust", "Thrust   /   Front", 1, "Sword and shield"
        return
    if group in ("Starters", "Wardrobe"):
        for i, outfit in enumerate(STARTERS):
            yield "walk", outfit + "   /   Walk", (1, 0, 2)[i], outfit
            if group == "Starters":
                yield "sprint", outfit + "   /   Run", (2, 1, 0)[i], outfit
        return
    if group == "Actions":
        yield "crouch", "Hearthside   /   Low walk", 1, "Hearthside"
        yield "stalk", "Forester   /   Stalk", 1, "Forester kit"
        yield "duel_kick", "Watch   /   Kick", 2, "Watch"
        yield "gather", "Forester   /   Gather", 1, "Forester kit"
        yield "talk", "Hearthside   /   Talk", 0, "Hearthside"
        return
    if group == "Highlights":
        yield "sprint", "Run   /   Quilted jerkin", 2, "Trail run"
        for direction, outfit in ((1, "Civic doublet"), (0, "Quilted jerkin"),
                                  (0, "Leather"), (1, "Forester"), (2, "Winter coat"), (3, "Watch mail")):
            yield "walk", "Walk   /   " + outfit, direction, outfit
        for action, direction in (("mine", 1), ("training_swing", 1), ("cast", 0), ("fish", 1)):
            label = next(rows[action] for rows in GROUPS.values() if action in rows)
            yield action, label, direction, "Leather"
        return
    if group == "Wanderers":
        yield "walk", "Walk   /   Civic doublet", 1, "Civic doublet"
        yield "walk", "Walk   /   Quilted jerkin", 0, "Quilted jerkin"
        yield "sprint", "Run   /   Quilted jerkin", 2, "Trail run"
        return
    if group == "Civic":
        for action, label in GROUPS[group].items():
            yield action, label, 0, "Resident"
        yield "training_swing", "Resident drill", 0, "Resident"
        yield "training_swing", "Dune mail drill", 2, "Dune mail"
        return
    for action, label in GROUPS[group].items():
        if action == "walk":
            for direction, compass in enumerate(("S", "SE", "E", "NE", "N", "NW", "W", "SW")):
                yield action, f"Walk   /   {compass}", direction, "Leather"
            continue
        front = action in ("idle", "read", "carry", "cast", "rest", "wait", "swim")
        side = action.startswith("duel_") or action in ("sleep", "dead", "sprint", "aim")
        yield action, label, 0 if front else 2 if side else 1, "Leather"


def duels():
    """Sample both roles using the same complete scene as an in-game exchange."""
    from worldseed.presentation.duel_scene import paint
    stage = SimpleNamespace(pg=pg, screen=pg.Surface((320, 164)))
    for player, opponent in (("female", "male"), ("male", "female")):
        attacker = custom_look(player, starting_appearance("village"),
                               dict(starting_gear("village"), hand="core:iron_sword"))
        defender = custom_look(opponent, starting_appearance("capital"),
                               dict(starting_gear("capital"), hand="core:iron_sword",
                                    offhand="core:wood_round_shield"))
        for move, label in (("swing", "Side cut"), ("thrust", "Thrust"), ("overhead", "Overhead")):
            for phase in range(12):
                paint(stage, stage.screen.get_rect(), (attacker, defender, False, False),
                      move, phase, landed=True)
                yield Image.frombytes("RGB", (320, 164), pg.image.tobytes(stage.screen, "RGB")), label, (
                    260 if phase == 11 else 80)


def frames(group):
    if group == "Duels":
        yield from duels()
        return
    grove = _grove(pg, False).subsurface((88, 26, 224, 128)).copy()
    water = None
    for x in (56, 168):
        pg.draw.ellipse(grove, (33, 52, 42), (x-21, 109, 42, 7))
    for action, label, direction, outfit in clips(group):
        backdrop = grove
        if action in ("swim", "fish", "spear", "net", "handfish"):
            if water is None:
                water = grove.copy()
                water.blit(RoadPainting(pg, 0).paper, (0, 92), (250, 180, 224, 36))
            backdrop = water
        phases, seconds = cycle(action)
        # Repeat short moves at game speed, keeping the caption long enough to read.
        compass = group == "Movement" and action == "walk"
        repeats = 2 if seconds < .9 and not compass and group not in ("Wardrobe", "Thrust") else 1
        if action in FALLS or group in ("Arms", "Shield", "Swordplay", "Sparring"):
            seconds = max(1.04, seconds)
            repeats = 1
        if group == "Wardrobe":
            seconds = 1.04
        if group == "Thrust":
            seconds = 1.2
        for repeat in range(repeats):
            for i, phase in enumerate(phases):
                implement = IMPLEMENTS.get(action, "")
                if group == "Casting" and outfit == "Forester kit":
                    implement = "core:jointed_fishing_rod"
                pose = Pose(*DIRECTIONS[direction], action, phase, implement)
                scene = backdrop.copy()
                for x, sex in ((56, "male"), (168, "female")):
                    frame = sprite(sex, pose, outfit)
                    scene.blit(frame, frame.get_rect(midbottom=(x, 114)))
                # GIF stores centiseconds. Round boundaries, never the per-frame rate.
                ticks = seconds * 100 / len(phases)
                ms = 10 * (round((i+1)*ticks) - round(i*ticks))
                if action in FALLS and i == len(phases)-1 and group != "Falls":
                    ms += 440
                if seconds < .4 and repeat == repeats-1 and i == len(phases)-1:
                    ms += 540
                yield Image.frombytes("RGB", scene.get_size(), pg.image.tobytes(scene, "RGB")), label, ms


def export(group, path, *, source=None):
    """Use one palette per reel to keep the landscape and captions stable."""
    assets = PACKAGE_ROOT / "assets"
    title = ImageFont.truetype(str(assets / "title.ttf"), 31)
    body = ImageFont.truetype(str(assets / "body.ttf"), 31)
    base = Image.new("RGB", (672, 516), "#102526")
    draw = ImageDraw.Draw(base)
    draw.text((24, 37), "Worldseed", "#efd29b", font=title, anchor="lm")
    captions = ("Attacker", "Defender") if group == "Duels" else ("Male", "Female")
    for x, label in zip((168, 504), captions):
        draw.text((x, 484), label, "#efe8d7", font=body, anchor="mm")
    rows = list(frames(group) if source is None else source)
    w, h = rows[0][0].size
    columns = 672 // w
    sample = Image.new("RGB", (672, 516 + h*((len(rows)+columns-1)//columns)))
    sample.paste(base)
    for i, (scene, _, _) in enumerate(rows):
        sample.paste(scene, ((i%columns)*w, 516+(i//columns)*h))
    palette = sample.quantize(256)
    images = []
    for scene, label, _ in rows:
        sheet = base.copy()
        ImageDraw.Draw(sheet).text((648, 37), label, "#efe8d7", font=body, anchor="rm")
        scale = min(672//w, 384//h)
        sheet.paste(scene.resize((w*scale, h*scale), Image.Resampling.NEAREST),
                    ((672-w*scale)//2, 70+(384-h*scale)//2))
        images.append(sheet.quantize(palette=palette, dither=Image.Dither.NONE))
    images[0].save(path, save_all=True, append_images=images[1:], loop=0,
                   duration=[ms for _, _, ms in rows], optimize=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".task-work/player-studio/preview"))
    groups = ("Starters", "Wardrobe", "Actions", "Thrust", "Wanderers", "Highlights", "Duels", *GROUPS, *SAMPLES)
    parser.add_argument("--group", choices=groups)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    for name in ([args.group] if args.group else groups):
        target = args.output / (name.lower().replace(" ", "-") + ".gif")
        export(name, target)
        print(target)
