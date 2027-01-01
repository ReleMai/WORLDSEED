"""Helmets follow the source gait without erasing the shoulders beneath them."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_head import head_surface
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.player_sprites import DIRECTIONS, Wardrobe
from worldseed.systems.appearance import default_appearance


class HeadgearFit(TestCase):
    def test_gait_keeps_the_crown_and_every_vest_pixel(self):
        for sex in ('female', 'male'):
            gear = {'head': 'core:steel_helmet', 'body': 'core:leather_vest'}
            actor = custom_look(sex, default_appearance(), gear)
            for direction in DIRECTIONS:
                for phase in range(-1, 8):
                    pose = Pose(*direction, 'idle' if phase < 0 else 'walk', phase)
                    look = replace(actor, pose=pose)
                    art = Wardrobe(pg, look)
                    frame = model_surface(pg, look)
                    vest = pg.mask.from_surface(art.garment('body', 'top'))
                    context = (sex, pose)
                    self.assertEqual(frame.get_bounding_rect().top,
                                     art.layer('body').get_bounding_rect().top, context)
                    self.assertEqual(pg.mask.from_surface(frame).overlap_area(vest, (0, 0)),
                                     vest.count(), context)
                    shoulders = frame.subsurface((0, 0, 96, 37))
                    self.assertEqual(len(pg.mask.from_surface(shoulders).connected_components()),
                                     1, context)

    def test_closed_helm_hides_all_facial_marks_in_every_direction(self):
        actor = custom_look('female', default_appearance(), {'head': 'core:steel_helmet'})
        for direction in DIRECTIONS:
            look = replace(actor, pose=Pose(*direction, 'duel_swing', 2))
            marked = replace(look, sex='male', skin=(95, 63, 39), eyes=(63, 193, 218),
                             scar='cross_cut', hair_color=(174, 99, 66), facial_hair='full_beard')
            self.assertEqual(pg.image.tobytes(head_surface(pg, look), 'RGBA'),
                             pg.image.tobytes(head_surface(pg, marked), 'RGBA'), direction)
