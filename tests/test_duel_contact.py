"""Measure the painted exchange, excluding sparks, weapon trails and shadows."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import pygame as pg

from worldseed.presentation import duel_scene
from worldseed.presentation.character_models import custom_look
from worldseed.systems.appearance import starting_appearance, starting_gear


def fighter(sex, weapon, shield=None):
    kit = dict(starting_gear('village'), hand='core:'+weapon)
    if shield:
        kit['offhand'] = 'core:'+shield
    return custom_look(sex, starting_appearance('village'), kit)


class DuelContactTests(TestCase):
    def frame(self, actors, move, phase, *, reply=False, landed=True):
        layers = []

        class Stage(pg.Surface):
            def blit(self, image, rect):
                layers.append((image, rect))
                return super().blit(image, rect)

        box = pg.Rect(0, 0, 320, 164)
        term = SimpleNamespace(pg=pg, screen=pg.Surface(box.size))
        with patch.object(duel_scene, '_grove', return_value=Stage(box.size)):
            duel_scene.paint(term, box, actors, move, phase, reply, landed)
        self.assertEqual(len(layers), 2)
        return layers

    def assert_contact(self, layers, reply):
        (body, at), (blade, start) = layers
        for image, rect in layers:
            self.assertEqual(rect.top+image.get_bounding_rect(128).bottom, 140)
        bounds = blade.get_bounding_rect(128)
        tip = bounds.left if reply else bounds.right-1
        self.assertTrue(any(
            blade.get_at((tip, y)).a >= 128 and
            at.collidepoint(start.x+tip, start.y+y) and
            body.get_at((start.x+tip-at.x, start.y+y-at.y)).a >= 128
            for y in range(bounds.top, bounds.bottom)))

    def test_extended_sword_touches_recipient_in_both_directions_and_miss_stays_clear(self):
        for sex in ('male', 'female'):
            for shield in (None, 'wood_round_shield', 'steel_tower_shield'):
                sword = fighter(sex, 'iron_sword', shield)
                target = replace(fighter('male', 'stores_axe'), player=False,
                                 resident=True, proportions=(89, 92))
                for reply in (False, True):
                    actors = (target, sword, False, False) if reply else (sword, target, False, False)
                    for move in ('swing', 'overhead', 'thrust'):
                        with self.subTest(sex=sex, shield=shield, move=move, reply=reply):
                            # Unencumbered cuts use a wider twelve-frame PixelLab arc.
                            phase = 6 if not reply and not shield and move != 'thrust' else 5
                            self.assert_contact(self.frame(actors, move, phase, reply=reply), reply)
                            if shield and not reply and move == 'thrust':
                                self.assert_contact(self.frame(actors, move, phase+1), False)
                            missed = self.frame(actors, move, phase, reply=reply, landed=False)
                            (body, at), (blade, start) = missed
                            self.assertIsNone(pg.mask.from_surface(body).overlap(
                                pg.mask.from_surface(blade), (start.x-at.x, start.y-at.y)))

    def test_axe_reply_meets_shield_on_extended_pose(self):
        for shield in ('steel_tower_shield', 'wood_round_shield'):
            actors = (fighter('female', 'iron_sword', shield),
                      fighter('male', 'stores_axe'), False, False)
            self.assert_contact(self.frame(actors, 'overhead', 6, reply=True), True)

    def test_countershot_leaves_the_opposing_bow_and_travels_toward_player(self):
        actors = (fighter('female', 'short_bow'), fighter('male', 'short_bow'), False, False)
        for reply in (False, True):
            with patch.object(pg.draw, 'polygon', wraps=pg.draw.polygon) as draw:
                for phase in (4, 5, 6, 7):
                    self.frame(actors, 'shot', phase, reply=reply)
            arrows = [call.args[2] for call in draw.call_args_list if call.args[1] == (241, 244, 216)]
            self.assertEqual(len(arrows), 3)
            facing = -1 if reply else 1
            for base, tip, _ in arrows:
                self.assertGreater(facing*(tip[0]-base[0]), 0)
            self.assertGreater(facing*(arrows[-1][1][0]-arrows[0][1][0]), 90)
