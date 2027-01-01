"""Check moving calves, crossed boots and foreground occlusion on actual poses."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.character_rig import Figure
from worldseed.presentation.leg_fittings import crossing_boot, leg_axes
from worldseed.presentation.player_sprites import DIRECTIONS, finished_layer, sheet
from worldseed.systems.appearance import starting_appearance


def alpha(frame):
    return pg.image.tobytes(frame, 'RGBA')[3::4]


class LegFittings(TestCase):
    def test_bent_far_guard_is_drawn_before_the_foreground_leg(self):
        for sex in ('male', 'female'):
            for dx in (-1, 1):
                pose = Pose(dx, 0, 'duel_kick', 2)
                plain = replace(custom_look(sex, starting_appearance('village')), pose=pose)
                far, near = Figure(pg, plain).sides
                slot = 'right_leg' if far < 0 else 'left_leg'
                equipped = replace(plain, gear=plain.gear + ((slot, 'core:shin_guard'),))
                bare, guarded, front = (Figure(pg, look) for look in (plain, equipped, plain))
                bare.leg(far)
                guarded.leg(far)
                self.assertNotEqual(pg.image.tobytes(bare.image, 'RGB'),
                                    pg.image.tobytes(guarded.image, 'RGB'))
                front.leg(near)
                guarded.leg(near)
                # The combined frame must retain the entire near silhouette.
                expected = guarded.image.copy()
                expected.blit(front.image, (0, 0))
                self.assertEqual(pg.image.tobytes(guarded.image, 'RGBA'),
                                 pg.image.tobytes(expected, 'RGBA'))

    def test_each_guard_tracks_the_leg_without_enlarging_the_walking_silhouette(self):
        for sex in ('male', 'female'):
            outfit = dict(legs='core:canvas_trousers', left_foot='core:walking_boot',
                          right_foot='core:walking_boot')
            base = custom_look(sex, starting_appearance('capital'), outfit)
            for col, direction in enumerate(DIRECTIONS):
                for row in range(9):
                    pose = Pose(*direction, 'walk' if row else 'idle', row-1)
                    look = replace(base, pose=pose)
                    plain = model_surface(pg, look)
                    for i, slot in enumerate(('right_leg', 'left_leg')):
                        gear = look.gear + ((slot, 'core:shin_guard'),)
                        frame = model_surface(pg, replace(look, gear=gear))
                        context = sex, pose, slot
                        self.assertEqual(alpha(frame), alpha(plain), context)
                        self.assertNotEqual(pg.image.tobytes(frame, 'RGB'),
                                            pg.image.tobytes(plain, 'RGB'), context)
                        knee, ankle = leg_axes(pg, sex, col, row)[i]
                        self.assertTrue(plain.get_at(knee).a, context)
                        self.assertTrue(plain.get_at(ankle).a, context)

    def test_moving_trim_preserves_painted_edges_and_crossed_boots_recombine(self):
        for sex in ('male', 'female'):
            for col in range(8):
                for row in range(9):
                    for cut, item in (('bottoms', 'reinforced_gaiters'), ('bottoms', 'layered_winter_trousers'),
                                      ('bottoms', 'leather_leggings'), ('shoes', 'walking_boot')):
                        original = sheet(pg, sex, cut).subsurface((96*col, 96*row, 96, 96))
                        fitted = finished_layer(pg, sex, col, row, cut, 'core:'+item, '')
                        self.assertEqual(alpha(fitted), alpha(original), (sex, col, row, item))
                    boots = sheet(pg, sex, 'shoes').subsurface((96*col, 96*row, 96, 96))
                    if len(pg.mask.from_surface(boots).connected_components(10)) == 1:
                        parts = [crossing_boot(pg, boots, sex, col, row, i) for i in (0, 1)]
                        self.assertFalse(pg.mask.from_surface(parts[0]).overlap(
                            pg.mask.from_surface(parts[1]), (0, 0)))
                        parts[0].blit(parts[1], (0, 0))
                        self.assertEqual(alpha(boots), alpha(parts[0]), (sex, col, row))
