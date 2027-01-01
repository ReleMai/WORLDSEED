"""The equipment stays in the actor's hands, with the boots on the ground."""
from dataclasses import replace
from math import dist
from unittest import TestCase
from unittest.mock import patch

import pygame as pg

from worldseed.presentation import character_rig, field_gear
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look
from worldseed.presentation.character_shields import SHIELDS, _width
from worldseed.presentation.human_actions import ARMED
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.systems.appearance import starting_appearance, starting_gear


class Probe(PlayerFigure):
    def leg(self, side):
        super().leg(side)
        self.ground = self.image.get_bounding_rect().bottom

    def finish_action(self):
        super().finish_action()
        self.with_gear = self.image.get_bounding_rect().bottom


def fighter(sex, shield='core:steel_tower_shield'):
    gear = dict(starting_gear('village'), hand='core:iron_sword', offhand=shield)
    return custom_look(sex, starting_appearance('village'), gear)


class CombatRigTests(TestCase):
    def test_armed_combat_keeps_tower_shield_off_the_head_and_equipment_above_the_soles(self):
        actions = sorted(ARMED) + ['strike', 'duel_swing', 'duel_thrust', 'duel_overhead',
                                   'duel_jab', 'duel_hit', 'duel_evade', 'duel_kick']
        for sex in ('female', 'male'):
            base = fighter(sex)
            for action in actions:
                for direction in DIRECTIONS:
                    for phase in range(12 if action.startswith('duel_') else 8):
                        pose = Pose(*direction, action, phase)
                        f = Probe(pg, replace(base, pose=pose))
                        frame = f.draw()
                        context = sex, pose
                        self.assertEqual(f.ground, f.with_gear, context)
                        self.assertEqual(frame.get_bounding_rect().bottom, 96, context)
                        self.assertGreaterEqual(dist(f.grips[-1], f.grips[1]), 5, context)
                        shield = f.gear['offhand']
                        rim = pg.Rect(0, 0, _width(f, shield), SHIELDS[shield][2])
                        rim.center = f.grips[1]
                        head = pg.Rect(f.chin[0]-10, f.chin[1]-22, 20, 22)
                        self.assertFalse(rim.colliderect(head), context)

    def test_sword_arc_and_thrust_leave_a_visible_blade_and_shield_in_profile(self):
        for sex in ('male', 'female'):
            for facing in (-1, 1):
                for action in ('duel_thrust', 'duel_swing', 'duel_overhead'):
                    points = []
                    for phase in (2, 5, 7):
                        look = replace(fighter(sex), pose=Pose(facing, 0, action, phase))
                        with patch.object(field_gear, 'held', wraps=field_gear.held) as held:
                            f = Probe(pg, look)
                            image = f.draw()
                        hand, tip = held.call_args.args[2:4]
                        self.assertEqual(hand, f.grips[-1])
                        points.append(tip)
                        if phase == 5:
                            self.assertGreaterEqual(dist(hand, tip), 26, (sex, facing, action))
                            with patch.object(character_rig, 'wear_shield', return_value=False):
                                plain = Probe(pg, look).draw()
                            self.assertGreater(sum(image.get_at((x,y)) != plain.get_at((x,y))
                                                   for x in range(96) for y in range(96)), 100)
                    if action == 'duel_thrust':
                        self.assertGreater(facing * (points[1][0]-points[0][0]), 14)
                    else:
                        self.assertGreater(points[2][1] - points[0][1], 40)

    def test_dodge_moves_the_head_back_with_both_boot_positions_fixed(self):
        for d in DIRECTIONS:
            start, low = (Probe(pg, replace(fighter('female'), pose=Pose(*d, 'dodge', i)))
                          for i in (0, 4))
            for figure in (start, low):
                figure.draw()
            self.assertGreater(dist(start.chin, low.chin), 10)
            for side in (1, -1):
                self.assertEqual(start.shins[side][-1], low.shins[side][-1])
