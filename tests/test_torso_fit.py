"""Protect moving sleeves and hands from the armour and coat above them."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look
from worldseed.presentation.character_rig import Figure
from worldseed.presentation.garment_patterns import CHESTS
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS, _source, finished_layer
from worldseed.presentation.torso_fit import coat_skirt, cuffs
from worldseed.systems.appearance import starting_appearance


class TorsoFit(TestCase):
    def test_rear_work_and_sword_grips_pass_behind_the_coat(self):
        class Probe(PlayerFigure):
            def jacket_layer(self):
                super().jacket_layer()
                self.back = self.image.subsurface((self.neck[0]-5, self.neck[1]+9, 10, 9)).copy()

            def head(self):
                back = self.image.subsurface((self.neck[0]-5, self.neck[1]+9, 10, 9))
                self.covered = pg.image.tobytes(back, 'RGB') == pg.image.tobytes(self.back, 'RGB')
                return super().head()

        gear = dict(body='core:marshal_plate', hand='core:steel_sword', offhand='core:iron_heater_shield')
        for sex in ('female', 'male'):
            base = custom_look(sex, starting_appearance('capital'), gear)
            for action in ('mine', 'chop', 'craft', 'duel_swing', 'shield_block'):
                for phase in range(8):
                    pose = Pose(0, -1, action, phase)
                    figure = Probe(pg, replace(base, pose=pose))
                    figure.draw()
                    self.assertTrue(figure.covered, (sex, pose))

    def test_underlayer_cannot_paint_over_the_plates_or_fill_arm_holes(self):
        for sex in ('female', 'male'):
            for col in range(8):
                for row in range(9):
                    cell = pg, sex, col, row
                    original = _source(*cell, 'top')
                    lining = cuffs(*cell, (45, 83, 95))
                    mask = pg.mask.from_surface(lining)
                    self.assertGreater(mask.count(), 0, cell)
                    self.assertEqual(mask.overlap_area(pg.mask.from_surface(original), (0, 0)),
                                     mask.count(), cell)
                    for p in mask.get_bounding_rects():
                        for y in range(p.top, p.bottom):
                            for x in range(p.left, p.right):
                                if mask.get_at((x, y)):
                                    c = original.get_at((x, y))
                                    self.assertGreater(c.g, c.r, (sex, col, row, x, y))
                    armour = finished_layer(*cell, 'top', 'core:marshal_plate', 'core:steel')
                    self.assertEqual(pg.image.tobytes(armour, 'RGBA')[3::4],
                                     pg.image.tobytes(original, 'RGBA')[3::4], cell)

    def test_split_hems_clear_the_passing_hand_and_forearm(self):
        for sex in ('female', 'male'):
            for col in range(8):
                for row in range(9):
                    cell = pg, sex, col, row
                    for item in ('core:sailcloth_travel_coat', 'core:layered_paper_coat'):
                        hem = pg.mask.from_surface(coat_skirt(*cell, item))
                        self.assertGreater(hem.count(), 20, (sex, col, row))
                        for layer in ('arms', 'skin'):
                            protected = pg.mask.from_surface(_source(*cell, layer))
                            self.assertIsNone(protected.overlap(hem, (0, 0)), (sex, col, row, layer))

    def test_work_and_combat_use_only_the_moving_chest(self):
        for sex in ('female', 'male'):
            base = custom_look(sex, starting_appearance('village'), {})
            for item in sorted(CHESTS):
                for direction in DIRECTIONS:
                    for action in ('mine', 'duel_swing'):
                        pose = Pose(*direction, action, 5)
                        look = replace(base, gear=(('body', item),), pose=pose)
                        figure = PlayerFigure(pg, look)
                        reference = Figure(pg, look)
                        reference.skin = figure.skin
                        figure.jacket_layer()
                        reference.jacket_layer()
                        self.assertEqual(pg.image.tobytes(figure.image, 'RGBA'),
                                         pg.image.tobytes(reference.image, 'RGBA'), (sex, item, pose))
