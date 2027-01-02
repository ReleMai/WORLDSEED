"""Dressed action poses that need the articulated player instead of a painted clip."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface, player_look
from worldseed.presentation.character_tailoring import BINDING, BOOTS, BREECHES, TUNICS
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.systems.appearance import APPEARANCE_COLORS, default_appearance, starting_appearance, starting_gear
from worldseed.systems.state import LivingWorldState


STYLES = (('village', 'hearth'), ('wilderness', 'forester'), ('capital', 'watch'))


def count(surface, color):
    return pg.mask.from_threshold(surface, color, (1, 1, 1, 255)).count()


def pixels(look):
    return pg.image.tobytes(model_surface(pg, look), 'RGBA')


class StarterActionOutfits(TestCase):
    def test_potter_keeps_a_distinct_apron_over_village_gear_in_motion(self):
        for sex in ("male", "female"):
            gear = starting_gear("potter")
            self.assertEqual(gear, starting_gear("village"))
            potter = custom_look(sex, starting_appearance("potter"), gear)
            village = custom_look(sex, starting_appearance("village"), gear)
            for phase, direction in enumerate(DIRECTIONS):
                for action in ("walk", "sprint", "mine"):
                    pose = Pose(*direction, action, phase)
                    with self.subTest(sex=sex, pose=pose):
                        self.assertTrue(pixels(replace(potter, pose=pose)) != pixels(replace(village, pose=pose)))

    def test_tailoring_follows_movement_combat_and_work_in_all_directions(self):
        gpu = GpuMaterialSource(pg)
        for origin, style in STYLES:
            for sex in ('male', 'female'):
                # A custom complexion keeps even the sprint on the joint rig.
                appearance = dict(starting_appearance(origin), skin='umber')
                state = LivingWorldState(player_sex=sex, player_origin=origin,
                                         player_appearance=appearance, player_equipment=starting_gear(origin))
                saved = state.to_dict()
                base = player_look(state)
                for phase, direction in enumerate(DIRECTIONS):
                    for action in ('sprint', 'duel_kick', 'mine'):
                        pose = Pose(*direction, action, phase)
                        look = replace(base, pose=pose)
                        frame = model_surface(pg, look)
                        with self.subTest(sex=sex, style=style, pose=pose):
                            self.assertEqual(frame.get_bounding_rect().bottom, 96)
                            for color in (TUNICS[style][sex == 'female'], BINDING[style],
                                          BREECHES[style][3], BOOTS[style][2]):
                                self.assertGreater(count(frame, color), 0, color)
                            self.assertEqual(gpu.character(look)[2], pixels(look))
                self.assertEqual(state.to_dict(), saved)

    def test_worn_slots_and_custom_dye_are_independent(self):
        for origin, style in STYLES:
            for sex in ('male', 'female'):
                appearance = dict(starting_appearance(origin), skin='olive', tunic='plum')
                gear = starting_gear(origin)
                look = replace(custom_look(sex, appearance, gear), pose=Pose(0, 1, 'guard', 1))
                image = model_surface(pg, look)
                self.assertGreater(count(image, look.tunic), 0)
                other = replace(look, skin=APPEARANCE_COLORS['umber'])
                self.assertTrue(pixels(look) != pixels(other), (origin, sex, 'skin'))
                self.assertFalse(count(image, TUNICS[style][sex == 'female']))
                for slot in gear:
                    reduced = replace(look, gear=tuple(pair for pair in look.gear if pair[0] != slot))
                    self.assertTrue(pixels(look) != pixels(reduced), (origin, sex, slot))
                self.assertEqual(gear, starting_gear(origin))

    def test_equipped_replacements_and_resident_materials_take_precedence(self):
        # The same armor covers all three cuts. Keep just one low shoe.
        gear = dict(shirt='core:linen_shirt', body='core:iron_lamellar_vest',
                    legs='core:leather_leggings', hands='core:leather_glove',
                    left_foot='core:hide_shoe', head='core:iron_helmet', hand='core:iron_sword')
        for sex in ('male', 'female'):
            frames = set()
            for origin, _ in STYLES:
                appearance = dict(starting_appearance(origin), tunic='wine')
                look = replace(custom_look(sex, appearance, gear), pose=Pose(0, 1, 'duel_swing', 5))
                frames.add(pixels(look))
                self.assertGreater(count(model_surface(pg, look), BOOTS['hearth'][2]), 0)
            self.assertEqual(len(frames), 1)
            villager = custom_look(sex, default_appearance(), starting_gear('village'))
            resident = replace(villager, pose=Pose(0, 1, 'sprint', 3), player=False, resident=True)
            frame = model_surface(pg, resident)
            for _, style in STYLES:
                self.assertFalse(count(frame, BREECHES[style][3]))
                self.assertFalse(count(frame, BOOTS[style][2]))
