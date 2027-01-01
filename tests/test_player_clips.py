"""Check the shipped atlas against the game's independent pose and equipment clocks."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

import pygame as pg

from tools.pack_player_clips import DEFAULT_ACTIONS, read_actions
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation import character_rig
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.player_clips import TOOLS, WEAPONS, action_frame, catalog, duel_frame
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS, Wardrobe, plate, sheet
from worldseed.systems.appearance import starting_appearance, starting_gear


def pixels(image):
    return pg.image.tobytes(image, 'RGBA')


def starter(sex, origin='village', action='crouch'):
    gear = starting_gear(origin)
    if action in WEAPONS:
        gear['hand'] = WEAPONS[action]
    return custom_look(sex, starting_appearance(origin), gear)


class PlayerClips(TestCase):
    def test_arena_keeps_full_scale_sword_strikes_with_matching_gear_only(self):
        for sex in ('male', 'female'):
            for move in ('duel_swing', 'duel_overhead', 'duel_thrust'):
                look = starter(sex, action=move)
                for phase in range(12):
                    fighter = replace(look, pose=Pose(1, 0, move, phase))
                    wide = duel_frame(pg, fighter)
                    self.assertEqual(wide.get_size(), (160, 120))
                    self.assertEqual(wide.get_bounding_rect().bottom, 120)
                    self.assertEqual(model_surface(pg, fighter).get_size(), (96, 96))
                    shield = replace(fighter, gear=fighter.gear+(('offhand','core:wood_round_shield'),))
                    self.assertIsNone(duel_frame(pg, shield))
                    self.assertIsNone(duel_frame(pg, replace(look, pose=Pose(-1, 0, move, phase))))
                    if move == 'duel_thrust' and phase == 5:
                        self.assertGreater(wide.get_bounding_rect().right, 150)

    def test_sword_and_shield_use_separate_anatomical_grips_through_the_thrust(self):
        # The character's right projects to screen left when facing the viewer.
        for sex in ('male', 'female'):
            gear = dict(starting_gear('capital'), hand='core:iron_sword', offhand='core:wood_round_shield')
            base = custom_look(sex, starting_appearance('capital'), gear)
            for direction in DIRECTIONS:
                for phase in range(12):
                    look = replace(base, pose=Pose(*direction, 'duel_thrust', phase))
                    figure = PlayerFigure(pg, look)
                    self.assertIsNone(action_frame(figure.art))
                    with patch.object(character_rig, 'wield', wraps=character_rig.wield) as weapon, \
                            patch.object(character_rig, 'wear_shield', wraps=character_rig.wear_shield) as shield:
                        figure.draw()
                    right, left = figure.grips[-1], figure.grips[1]
                    weapon.assert_called_once_with(figure, right, left, gear['hand'])
                    shield.assert_called_once_with(figure, left, gear['offhand'])
                    if direction == (0, 1):
                        self.assertLess(right[0], left[0])
                    elif direction == (0, -1):
                        self.assertGreater(right[0], left[0])

    def test_atlas_covers_both_characters_with_no_missing_or_reused_cells(self):
        data = catalog()
        actions = read_actions(DEFAULT_ACTIONS)
        self.assertEqual(data['version'], 1)
        for sex in ('male', 'female'):
            self.assertEqual(data[sex].keys(), actions.keys())
            size = sheet(pg, sex, 'clips').get_size()
            self.assertEqual(size[0], data['columns'] * 96)
            for suffix in ('tunic', 'breeches', 'boots'):
                self.assertEqual(sheet(pg, sex, 'clips_' + suffix).get_size(), size)
                self.assertEqual(sheet(pg, sex, 'run_' + suffix).get_size(), (768, 768))
            cells = []
            for key, (_, preferred) in actions.items():
                directions = data[sex][key]
                self.assertIn(str(preferred), directions)
                if key in ('stalk', 'crouch', 'gather', 'work', 'guard', 'strike'):
                    self.assertEqual(set(directions), set('01234567'))
                for d, (first, count) in directions.items():
                    self.assertIn(d, set('01234567'))
                    frames = set()
                    for i in range(first, first + count):
                        cells.append(i)
                        y, x = divmod(i, data['columns'])
                        cell = plate(pg, sex, x, y, 'clips')
                        self.assertEqual(cell.get_bounding_rect().bottom, 96, (sex, key, d, i))
                        frames.add(pixels(cell))
                    self.assertGreater(len(frames), 1, (sex, key, d))
            self.assertEqual(cells, list(range(len(cells))))

    def test_starters_use_native_phases_only_where_the_pose_fits(self):
        gpu = GpuMaterialSource(pg)
        for sex in ('male', 'female'):
            for origin in ('wilderness', 'village', 'capital'):
                for key, rows in catalog()[sex].items():
                    look = starter(sex, origin, key)
                    for col in rows:
                        direction = DIRECTIONS[int(col)]
                        wide = col in catalog()['preview_only'][sex].get(key, ())
                        for phase in range(12 if key.startswith('duel_') else 8):
                            pose = Pose(*direction, key, phase, TOOLS.get(key, ''))
                            actor = replace(look, pose=pose)
                            native = action_frame(Wardrobe(pg, actor))
                            self.assertEqual(native is None, wide, (sex, key, col, phase))
                            image = model_surface(pg, actor)
                            self.assertEqual(image.get_size(), (96, 96))
                            if not wide:
                                self.assertEqual(pixels(image), pixels(native))
                            self.assertEqual(gpu.character(actor)[2], pixels(image))

    def test_unsupported_equipment_face_tool_and_direction_keep_the_rig(self):
        for sex in ('male', 'female'):
            base = replace(starter(sex), pose=Pose(1, 0, 'crouch', 3))
            self.assertIsNotNone(action_frame(Wardrobe(pg, base)))
            for change in (dict(gear=base.gear + (('head', 'core:iron_helmet'),)),
                           dict(gear=base.gear + (('hand', 'core:iron_sword'),)),
                           dict(gear=tuple(p for p in base.gear if p[0] != 'left_foot')),
                           dict(hair='waves'), dict(scar='chin'), dict(cargo='logs'),
                           dict(player=False, resident=True),
                           dict(pose=Pose(1, 1, 'mine', 4, 'core:stone_pick')),
                           dict(pose=Pose(0, -1, 'duel_kick', 4))):
                altered = replace(base, **change)
                self.assertIsNone(action_frame(Wardrobe(pg, altered)), change)

    def test_sprint_dyes_and_shirt_removal_follow_every_stride(self):
        for sex in ('male', 'female'):
            for origin in ('village', 'wilderness', 'capital'):
                look = starter(sex, origin)
                for direction in DIRECTIONS:
                    for phase in range(8):
                        actor = replace(look, pose=Pose(*direction, 'sprint', phase))
                        bare = replace(actor, gear=tuple(p for p in look.gear if p[0] != 'shirt'))
                        original = pixels(model_surface(pg, actor))
                        self.assertNotEqual(original, pixels(model_surface(pg, bare)))
                        self.assertNotEqual(original, pixels(model_surface(pg, replace(actor, tunic=(186, 32, 87)))))
