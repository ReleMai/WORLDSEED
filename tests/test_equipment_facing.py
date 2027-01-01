"""Measure the actual icon edge as well as the direction of its moving shaft."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import pygame as pg

from worldseed.presentation import field_gear
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.systems.appearance import starting_appearance, starting_gear


class EquipmentFacing(TestCase):
    def test_gilt_stiletto_presents_point_instead_of_pommel(self):
        blade = field_gear._upright(pg, 'core:gilt_stiletto', 80, 60)
        mask = pg.mask.from_surface(blade, 99)
        widths = [sum(mask.get_at((x, y)) for x in range(blade.get_width()))
                  for y in range(80)]
        self.assertLess(widths[3], widths[73])
        self.assertGreater(widths.index(max(widths)), 40)  # Crossguard near the grip.

    def test_axe_edge_leads_on_both_sides_of_a_downstroke(self):
        f = SimpleNamespace(pg=pg, image=pg.Surface((96, 96), pg.SRCALPHA))
        for item in ('stores_axe', 'red_hatchet', 'felling_axe', 'stone_axe'):
            for side in (-1, 1):
                f.image.fill((0, 0, 0, 0))
                hand = (48, 48)
                self.assertTrue(field_gear.held(f, 'core:' + item, hand, (48+side*30, 48),
                                               8, 26, facing=side))
                self.assertGreater(f.image.get_at(hand).a, 100)
                head = f.image.subsurface((48 if side > 0 else 8, 0, 40, 96))
                # At a horizontal shaft angle, the wide cutting edge points down.
                lower = pg.mask.from_surface(head.subsurface((0, 54, 40, 18))).count()
                upper = pg.mask.from_surface(head.subsurface((0, 24, 40, 19))).count()
                self.assertGreater(lower, upper, (item, side))

    def test_turning_tracks_actor_not_tip_during_backswing(self):
        for sex in ('male', 'female'):
            for action, name in (('axe_swing', 'stores_axe'), ('chop', 'stone_axe'),
                                 ('mine', 'steel_pick'), ('knife_stab', 'gilt_stiletto')):
                tool = 'core:' + name
                kit = dict(starting_gear('capital'), hand=tool, head='core:iron_helmet')
                actor = custom_look(sex, starting_appearance('capital'), kit)
                work = action in ('chop', 'mine')
                for dx, dy in DIRECTIONS:
                    with patch.object(field_gear, 'held', wraps=field_gear.held) as calls:
                        for phase in range(8):
                            pose = Pose(dx, dy, action, phase, tool if work else '')
                            PlayerFigure(pg, replace(actor, pose=pose)).draw()
                    self.assertEqual(calls.call_count, 8, (sex, pose))
                    facing = dx or (1 if work else -dy)
                    self.assertEqual({c.kwargs['facing'] for c in calls.call_args_list}, {facing})
                    self.assertEqual({c.args[1] for c in calls.call_args_list}, {tool})
                    if dx and action == 'chop':
                        # The axe starts behind the hand and passes in front.
                        offsets = [(c.args[3][0] - c.args[2][0])*dx for c in calls.call_args_list]
                        self.assertLess(min(offsets), 0)
                        self.assertGreater(max(offsets), 15)
