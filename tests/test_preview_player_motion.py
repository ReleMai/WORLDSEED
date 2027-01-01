"""The mobile gallery follows current gameplay gestures and renderer poses."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from PIL import Image, ImageChops, ImageSequence, ImageStat
import pygame as pg

from tools.preview_player_motion import GROUPS, OUTFITS, clips, cycle, export, frames, sprite
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.presentation.work_motion import CYCLES
from worldseed.systems.appearance import default_appearance
from worldseed.systems.fighting import MOVES


class PlayerMotionGalleryTests(TestCase):
    def test_duels_show_both_wanderers_attacking_in_the_actual_scene(self):
        reel = list(frames("Duels"))
        self.assertEqual(len(reel), 72)
        for i in range(0, 72, 12):
            guard, label, _ = reel[i]
            contact = reel[i+6][0]
            self.assertEqual(guard.size, (320, 164))
            self.assertNotEqual(guard.tobytes(), contact.tobytes(), label)
        self.assertNotEqual(reel[0][0].tobytes(), reel[36][0].tobytes())

    def test_catalog_covers_timed_gestures_duels_and_held_poses_once(self):
        moves = {"duel_" + move.motion for family in MOVES.values() for move in family}
        actions = [key for group in GROUPS.values() for key in group]
        expected = moves | set(CYCLES) | {
            "limp", "die", "collapse", "rise", "lie_down", "wake",
            "duel_shot", "duel_evade", "duel_hit", "strike", "guard", "aim",
            "walk", "sprint", "crouch", "stalk", "idle", "sleep", "dead", "downed",
        }
        self.assertCountEqual(actions, expected)
        for group, rows in GROUPS.items():
            self.assertLessEqual(set(rows), {action for action, *_ in clips(group)})
        for key, seconds in CYCLES.items():
            self.assertEqual(cycle(key), (range(8), seconds))

    def test_all_walk_headings_use_the_equipped_player_renderer(self):
        directions = [DIRECTIONS[i] for key, _, i, _ in clips("Movement") if key == "walk"]
        self.assertEqual(tuple(directions), DIRECTIONS)
        for sex in ("male", "female"):
            base = custom_look(sex, default_appearance(), OUTFITS["Leather"])
            for direction in directions:
                for phase in cycle("walk")[0]:
                    pose = Pose(*direction, "walk", phase)
                    image = sprite(sex, pose, "Leather")
                    self.assertEqual(image.get_bounding_rect().bottom, 96)
                    expected = model_surface(pg, replace(base, pose=pose))
                    self.assertEqual(pg.image.tobytes(image, "RGBA"), pg.image.tobytes(expected, "RGBA"))

    def test_civic_reel_decodes_with_the_original_cycle_time(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "civic.gif"
            export("Civic", path)
            with Image.open(path) as reel:
                self.assertEqual(reel.info["loop"], 0)
                self.assertTrue(reel.is_animated)
                scene, _, _ = next(frames("Civic"))
                picture = reel.crop((0, 70, 672, 454)).convert("RGB")
                preview = picture.resize(scene.size, Image.Resampling.NEAREST)
                # Account for GIF palette rounding but catch blank or misframed exports.
                self.assertLess(max(ImageStat.Stat(ImageChops.difference(preview, scene)).mean), 5)
                duration = sum(frame.info["duration"] for frame in ImageSequence.Iterator(reel))
                self.assertEqual(duration, round(1000 * sum(CYCLES[k] for k, *_ in clips("Civic"))))
