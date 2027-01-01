"""Numeric frame parity and reusing only admitted, unchanged draw commands."""
from dataclasses import replace
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain import poses, worker
from worldseed.presentation import clip_phases, player_clips
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.worldspace import WorldFoot
from worldseed.systems.appearance import default_appearance


class PoseBatches(unittest.TestCase):
    def test_all_playable_facings_keep_the_original_phase_mapping(self):
        data = player_clips.catalog()
        table = player_clips.phase_index()
        for sex in ("male", "female"):
            for action, facings in data[sex].items():
                for facing, (first, count) in facings.items():
                    key = sex, action, int(facing)
                    if facing in data["preview_only"][sex].get(action, ()):
                        self.assertNotIn(key, table)
                        continue
                    period = 12 if action.startswith("duel_") else 8
                    if count == 9:
                        first, count = first + 1, 8
                    expected = tuple(divmod(first + round(p * (count - 1) / (period - 1)), data["columns"])
                                     for p in range(period))
                    self.assertEqual(table[key], expected, key)

    def test_invalid_shape_or_worker_error_preserves_python(self):
        fallback = player_clips.phase_index
        client = Mock()
        client.simulation.side_effect = [([], 0), OSError("closed")]
        for _ in range(2):
            with poses.pose_batches(client) as stats:
                self.assertEqual((stats["batches"], stats["fallback"], stats["errors"]), (0, 1, 1))
                self.assertIs(player_clips.phase_index, fallback)

    def test_verify_rejects_shifted_interior_frame(self):
        specs = clip_phases.specifications(player_clips.catalog())
        cells = clip_phases.python_cells(specs)
        cells[1] = cells[0] if cells[1] != cells[0] else cells[2]
        client = Mock()
        client.simulation.return_value = cells, 0
        with self.assertRaises(AssertionError), poses.pose_batches(client, verify=True):
            self.fail("Mismatched frames must never reach a draw")

    @unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "local Blood build required")
    def test_native_whole_atlas_and_all_supported_frame_counts(self):
        fallback = player_clips.phase_index
        specs = {(count, period): (count * 100, count, period)
                 for count in range(2, 41) for period in (8, 12)}
        with worker.terrain_worker(require_full=True) as client:
            cells, _ = poses.native_cells(client, specs)
            self.assertEqual(cells, clip_phases.python_cells(specs))
            with poses.pose_batches(client, verify=True) as stats:
                self.assertEqual(player_clips.phase_index(), fallback())
                self.assertIsNot(player_clips.phase_index, fallback)
                self.assertEqual((stats["batches"], stats["verified"], stats["errors"]), (1, 1, 0))
                self.assertEqual(stats["cells"], sum(map(len, fallback().values())))
        self.assertIs(player_clips.phase_index, fallback)


class AnimatedShadows(unittest.TestCase):
    def test_actor_and_shadow_share_pose_but_keep_separate_clips(self):
        motion = LocalMotion()
        look = custom_look("male", default_appearance(), {})
        source = SimpleNamespace(actors=(), viewer=WorldFoot(1, 1), viewer_look=look)
        materials = Mock()
        materials.character.return_value = "pose", 1, bytes(16), 2, 2
        actor = SpriteCommand("actor:gpu-viewer", "base", 1, bytes(4), 1, 1,
                              (2, 3, 12, 16), ((2, 3, 10, 13),))
        shadow = replace(actor, visual_id="sun-shadow:cast:" + actor.visual_id,
                         clip_rects=((3, 5, 4, 6),), cast_skew=.2)
        commands = shadow, actor
        motion.capture(source, commands, 50, None, 0, materials=materials)
        pose = Pose(1, 0, "walk", 3)
        with patch.object(motion, "_pose", wraps=motion._pose) as sample:
            first = motion.animate(commands, .1, pose)
            self.assertEqual(sample.call_count, 1)
        materials.character.assert_called_once_with(replace(look, pose=pose))
        self.assertIs(first[0].rgba, first[1].rgba)
        for old, new in zip(commands, first):
            self.assertEqual(new, replace(old, texture_id="pose", rgba=bytes(16), image_w=2, image_h=2))
        second = motion.animate(commands, .12, pose)
        self.assertIs(first[0], second[0])
        self.assertIs(first[1], second[1])
        changed = replace(actor, bounds=(3, 3, 13, 16))
        third = motion.animate((shadow, changed), .14, pose)
        self.assertEqual(third[1].bounds, changed.bounds)
        self.assertEqual(materials.character.call_count, 2)
        motion.animate(commands, .15, replace(pose, phase=4))
        self.assertEqual(materials.character.call_count, 3)
        motion.capture(source, commands, 40, None, .16, materials=materials)
        hit = motion.animate(commands, .17, pose)
        self.assertEqual(materials.character.call_count, 4)
        self.assertEqual((hit[0].opacity, hit[1].opacity), (1., .7))
        self.assertEqual(motion.animate(commands, .18, pose, reduced=True)[1].opacity, 1.)
        hidden = tuple(replace(c, remembered=True) for c in commands)
        self.assertEqual(motion.animate(hidden, .19, pose), hidden)
        self.assertFalse(motion._animated)
