"""Gloves, tools and shields share the same moving hands."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import pygame as pg

from worldseed.presentation import character_tailoring
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS, wrist_points
from worldseed.systems.appearance import default_appearance


class WristFit(TestCase):
    def test_crossing_the_hip_hides_the_far_hand_then_reveals_the_same_item(self):
        for sex in ('female', 'male'):
            bare = custom_look(sex, default_appearance(), {})
            for slot, item, dx in (('hand', 'crude_knife', -1),
                                   ('left_hand', 'leather_glove', 1),
                                   ('left_arm', 'forearm_wrap', 1)):
                equipped = replace(bare, gear=((slot, 'core:'+item),))
                for phase, visible in ((2, True), (3 if dx > 0 else 4, False), (6, True)):
                    pose = Pose(dx, 0, 'walk', phase)
                    def render(look):
                        return pg.image.tobytes(model_surface(pg, replace(look, pose=pose)), 'RGBA')
                    self.assertEqual(render(equipped) != render(bare), visible, (sex, item, pose))

    def test_far_grip_never_jumps_from_one_hip_edge_to_the_other(self):
        for sex in ('female', 'male'):
            for col, far in ((2, 1), (6, 0)):
                xs = [wrist_points(pg, sex, col, r)[far][0] for r in range(1, 9)]
                self.assertLessEqual(max(abs(a-b) for a, b in zip(xs, xs[1:]+xs[:1])), 11)
                self.assertLess(min(xs), 42)
                self.assertGreater(max(xs), 55)

    def test_grip_inside_every_visible_palm_and_no_extra_shield_arm(self):
        for sex in ('female', 'male'):
            actor = custom_look(sex, default_appearance(), {'hands': 'core:plated_mining_gauntlets'})
            for direction in DIRECTIONS:
                for phase in range(-1, 8):
                    pose = Pose(*direction, 'idle' if phase < 0 else 'walk', phase)
                    look = replace(actor, pose=pose)
                    figure = PlayerFigure(pg, look)
                    bare = figure.draw()
                    gloves = figure.art.layer('plated_mining_gauntlets')
                    for palm in pg.mask.from_surface(gloves, 0).connected_components(10):
                        self.assertTrue(any(palm.get_at(p) for p in figure.grips.values()), (sex, pose))
                    shield = replace(look, gear=look.gear + (('offhand', 'core:steel_tower_shield'),))
                    with patch('worldseed.presentation.player_rig.wear_shield'):
                        arms = PlayerFigure(pg, shield).draw()
                    self.assertEqual(pg.image.tobytes(bare, 'RGBA'),
                                     pg.image.tobytes(arms, 'RGBA'), (sex, pose))

    def test_two_handed_cuff_uses_final_support_grip(self):
        gear = {'hand': 'core:felling_axe', 'left_arm': 'core:forearm_wrap',
                'right_hand': 'core:leather_glove'}
        for sex in ('female', 'male'):
            actor = custom_look(sex, default_appearance(), gear)
            for direction in DIRECTIONS:
                figure = PlayerFigure(pg, replace(actor, pose=Pose(*direction, 'walk', 2)))
                with patch.object(character_tailoring, 'forearm', wraps=character_tailoring.forearm) as cuff:
                    figure.draw()
                self.assertEqual(cuff.call_count, 2)
                for side in (-1, 1):
                    cuff.assert_any_call(figure, figure.elbows[side], figure.grips[side], side)
