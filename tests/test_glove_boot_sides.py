"""Right and left are anatomical, including when the camera sees the back."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.player_sprites import DIRECTIONS, joints
from worldseed.systems.appearance import starting_appearance


class GloveAndBootSides(TestCase):
    def render(self, sex, sides, pose, item, slot):
        worn = {'shirt': 'core:linen_shirt', 'legs': 'core:canvas_trousers'}
        for side in sides:
            worn[f'{side}_{slot}'] = 'core:' + item
        look = custom_look(sex, starting_appearance('village'), worn)
        return model_surface(pg, replace(look, pose=pose))

    def test_facing_camera_reverses_screen_side_for_each_single_piece(self):
        for sex in ('male', 'female'):
            for dy in (1, -1):
                for slot, item in (('hand', 'leather_glove'), ('foot', 'walking_boot'), ('foot', 'hide_shoe')):
                    pose = Pose(0, dy)
                    pair = self.render(sex, ('left', 'right'), pose, item, slot)
                    for side in ('left', 'right'):
                        one = self.render(sex, (side,), pose, item, slot)
                        x = 48 if (side == 'left') == (dy > 0) else 0
                        def half(img, left):
                            return pg.image.tobytes(img.subsurface((left, 0, 48, 96)), 'RGBA')
                        self.assertEqual(half(pair, x), half(one, x), (sex, dy, item, side))
                        self.assertNotEqual(half(pair, 48-x), half(one, 48-x), (sex, dy, item, side))

    def test_both_sides_through_strides_and_work(self):
        for sex in ('male', 'female'):
            for col, heading in enumerate(DIRECTIONS):
                if heading[0]:
                    _, first = joints(pg, sex, col, 3)
                    _, second = joints(pg, sex, col, 7)
                    self.assertNotEqual(first[0].centerx < first[1].centerx, second[0].centerx < second[1].centerx)
                for pose in [Pose(*heading, 'walk', i) for i in range(8)] + [
                        Pose(*heading, 'chop', 4, 'core:felling_axe'), Pose(*heading, 'duel_swing', 5)]:
                    for slot, item in (('hand', 'leather_glove'), ('foot', 'walking_boot'), ('foot', 'hide_shoe')):
                        frames = [self.render(sex, (side,), pose, item, slot) for side in ('left', 'right')]
                        self.assertNotEqual(*(pg.image.tobytes(s, 'RGBA') for s in frames), msg=(sex, pose, item))
                        for frame in frames:
                            self.assertEqual(frame.get_bounding_rect().bottom, 96, (sex, pose, item))
                            self.assertEqual(len(pg.mask.from_surface(frame).connected_components(10)), 1,
                                             (sex, pose, item))
