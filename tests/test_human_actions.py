"""Presentation checks using the same held slots and appearances as live play."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase

import pygame as pg

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.actor_poses import Pose, Step, posture
from worldseed.presentation.character_models import model_surface, player_look
from worldseed.presentation.human_actions import ARMED
from worldseed.presentation.player_clips import TOOLS, action_frame, catalog
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS, Wardrobe
from worldseed.presentation.work_motion import command_gesture
from worldseed.presentation.worldspace import WorldFoot
from worldseed.sim.commands import (AttackCommand, ClearReadyWeaponCommand, CompanionCommand, GuardCommand,
                                    ShieldBashCommand, WaitCommand)
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.systems.appearance import starting_appearance, starting_gear
from worldseed.systems.state import LivingWorldState


class HumanActions(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState(player_appearance=starting_appearance('village'),
                                      player_equipment=starting_gear('village'))

    def test_selected_implement_matches_command_snapshot_in_all_directions(self):
        for sex in ('male', 'female'):
            self.state.player_sex = sex
            for action, item in TOOLS.items():
                weapon = self.registry.items[item].weapon_damage > 0
                self.state.player_held_tool = '' if weapon else item
                self.state.player_readied_weapon = item if weapon else ''
                look = player_look(self.state)
                self.assertEqual(dict(look.gear)['hand'], item)
                for i, direction in enumerate(DIRECTIONS):
                    if action == 'saw' and i != 1:
                        continue
                    for phase in range(8):
                        pose = Pose(*direction, action, phase, item)
                        actor = replace(look, pose=pose)
                        native = action_frame(Wardrobe(pg, actor))
                        chop_rig = (0, 2) if sex == 'male' else (2, 6)
                        if action == 'fish' or (action == 'chop' and i in chop_rig):
                            # These takes crop the line or lose the axe stroke.
                            self.assertIsNone(native, (sex, pose))
                            self.assertEqual(PlayerFigure(pg, actor).work.action, action)
                        else:
                            self.assertIsNotNone(native, (sex, pose))
                        wrong = dict(actor.gear, hand='core:iron_sword')
                        mismatched = replace(actor, gear=tuple(wrong.items()))
                        self.assertIsNone(action_frame(Wardrobe(pg, mismatched)))

    def test_injury_is_a_distance_driven_gait_and_blackout_has_priority(self):
        self.state.player_wounds = [dict(part='right_leg', fracture=True, bleeding=1)]
        pose = posture(self.state, 100, player=True)
        self.assertEqual(pose.action, 'limp')
        step = Step(WorldFoot(0.,0.), (0,1), 0., 0., 'idle')
        next_step = step.next(WorldFoot(.3,0.), pose, .1, player=True, sprint=True)
        self.assertEqual(next_step.action, 'limp')
        self.assertGreater(next_step.distance, 0)
        sim = Box(state=self.state)
        self.assertEqual(command_gesture(WaitCommand(1), sim=sim).action, 'bleed')
        self.state.player_wounds.append(dict(part='left_leg', fracture=True))
        self.assertEqual(posture(self.state, 100, player=True).action, 'crawl')
        self.state.player_wounds[0]['blackout_until'] = 101
        self.assertEqual(posture(self.state, 100, player=True).action, 'downed')

    def test_weapon_family_and_real_offhand_drive_combat_gestures(self):
        sim = Box(state=self.state)
        def motion(command):
            return command_gesture(command, sim=sim).action
        self.assertEqual(motion(GuardCommand(1)), 'guard')
        self.state.player_equipment['offhand'] = 'core:wood_round_shield'
        self.assertEqual(motion(GuardCommand(1)), 'shield_block')
        self.assertEqual(motion(ShieldBashCommand(1)), 'shield_bash')
        self.assertEqual(motion(CompanionCommand(1, 'friend')), 'handshake')
        for weapon, expected in [('stone_knife', 'knife_stab'), ('wooden_spear', 'spear_thrust'),
                                 ('stores_axe', 'axe_swing'), ('iron_sword', 'strike')]:
            self.state.player_readied_weapon = 'core:' + weapon
            self.assertEqual(motion(AttackCommand(1)), expected)

    def test_weapon_and_shield_grips_keep_their_sides(self):
        self.state.player_readied_weapon = 'core:iron_sword'
        self.state.player_equipment['offhand'] = 'core:wood_round_shield'
        for sex in ('male', 'female'):
            self.state.player_sex = sex
            base = player_look(self.state)
            for action in ARMED:
                for direction in DIRECTIONS:
                    for phase in range(8):
                        actor = replace(base, pose=Pose(*direction, action, phase))
                        figure = PlayerFigure(pg, actor)
                        self.assertIsNone(action_frame(figure.art))
                        self.assertEqual(figure.draw().get_bounding_rect().bottom, 96)
                        expected = dict(base.gear)
                        if action == 'sheathe' and phase == 7:
                            del expected['hand']
                        self.assertEqual(figure.gear, expected)
                        if direction[0] == 0:
                            right, left = figure.grips[-1], figure.grips[1]
                            self.assertGreater((left[0]-right[0])*direction[1], 0)

    def test_sheathing_keeps_only_the_previous_visible_item_until_release(self):
        look = player_look(self.state)
        previous = replace(look, gear=look.gear + (('hand', 'core:steel_sword'),))
        for snapshot in (None, Box(viewer_look=previous)):
            term = Box(_snapshot=snapshot, _visible_hand='core:steel_sword', _reduced_motion=False)
            PygameTerminal._begin_action_progress(term, ClearReadyWeaponCommand(1), 1)
            for t in (0, .5, 1):
                term._action_progress_fraction = t
                pose = PygameTerminal._gesture_pose(term, look.pose)
                hand = PlayerFigure(pg, replace(look, pose=pose)).gear.get('hand')
                self.assertEqual(hand, 'core:steel_sword' if t < 1 else None)
            self.assertNotIn('hand', dict(look.gear))

    def test_completed_pixel_falls_hold_the_last_painted_frame(self):
        for sex in ('male', 'female'):
            self.state.player_sex = sex
            base = player_look(self.state)
            for key in ('die', 'rise', 'limp'):
                self.assertEqual(set(catalog()[sex][key]), set('01234567'))
            for key, end in [('die', 'dead'), ('collapse', 'downed'), ('lie_down', 'sleep')]:
                for d in catalog()[sex][key]:
                    def pixels(action, phase):
                        pose = Pose(*DIRECTIONS[int(d)], action, phase)
                        return pg.image.tobytes(model_surface(pg, replace(base, pose=pose)), 'RGBA')
                    self.assertEqual(pixels(key, 7), pixels(end, -1))
                    if key != 'die':
                        recovery = 'rise' if key == 'collapse' else 'wake'
                        self.assertEqual(pixels(recovery, 0), pixels(end, -1))
                        self.assertEqual(pixels(recovery, 7), pixels('idle', -1))
