"""Presentation transitions never own injury, sleep or the save checkpoint."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import Mock, patch

import pygame as pg

from worldseed.presentation import duel_scene
from worldseed.presentation.actor_poses import Pose, Gait
from worldseed.presentation.character_models import custom_look, model_surface, npc_look
from worldseed.presentation.fall_motion import SECONDS
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.presentation.work_motion import command_gesture, progress_pose
from worldseed.presentation.worldspace import WorldFoot
from worldseed.presentation.worldspace_adapter import PreparedActor
from worldseed.sim.commands import RestCommand
from worldseed.systems.appearance import starting_appearance, starting_gear
from worldseed.ui import final_moments
from tests.test_actor_animation import scene


def clothed(sex='female'):
    appearance = dict(starting_appearance('wilderness'), skin='umber')
    gear = dict(starting_gear('wilderness'), hand='core:iron_sword',
                head='core:iron_helmet', body='core:iron_lamellar_vest')
    return custom_look(sex, appearance, gear)


class MotionTests(TestCase):
    def test_hold_one_shot_and_recover_without_replaying_on_load(self):
        gait = Gait()
        def observe(action, now, space=0):
            pose = Pose(-1, 0, action)
            gait.sample(space, [('player', WorldFoot(.5, .5), pose, True)], now)
            return gait.pose('player', pose, now)

        self.assertEqual(observe('downed', 0).action, 'downed')
        for sec, held, clip in ((1, 'idle', 'rise'), (2, 'downed', 'collapse'), (3, 'idle', 'rise'),
                                (4, 'sleep', 'lie_down'), (6, 'idle', 'wake')):
            self.assertEqual(observe(held, sec), Pose(-1, 0, clip, 0))
            for i in range(8):
                self.assertEqual(observe(held, sec + (i+.1)*SECONDS[clip]/8), Pose(-1, 0, clip, i))
            self.assertEqual(observe(held, sec + SECONDS[clip] + .01), Pose(-1, 0, held))
        self.assertEqual(observe('dead', 8, 'room').action, 'dead')
        gait.sample('room', [], 9)
        self.assertFalse(gait.transitions or gait.resting)

    def test_walking_interrupts_recovery_and_animal_poses_stay_unchanged(self):
        gait = Gait()
        for now, x, action, expected in ((0, .5, 'downed', 'downed'), (1, .5, 'idle', 'rise'),
                                        (1.1, .7, 'idle', 'walk')):
            actor = Pose(action=action)
            animal = Pose(action='sleep' if now else 'idle')
            gait.sample(0, [('player', WorldFoot(x, .5), actor, True),
                            ('actor:creature:1', WorldFoot(.5, .5), animal, False)], now)
            self.assertEqual(gait.pose('player', actor, now).action, expected)
            self.assertEqual(gait.pose('actor:creature:1', animal, now), animal)
        self.assertFalse(gait.transitions)

    def test_seen_death_follows_body_id_without_a_second_body_or_visibility_leak(self):
        motion = LocalMotion()
        material = GpuMaterialSource(pg)
        actor = replace(clothed(), resident=True, player=False)
        living = PreparedActor('npc:one', 'core:npc', WorldFoot(.5, .5), True, look=actor)
        corpse = replace(living, uid='body:one', look=replace(actor, pose=Pose(action='dead')))
        state = Box(legacy=[], npcs={'one': Box(alive=False, hp=0, x=0, y=0, z=0)}, interior_actors={})
        initial = motion.with_fallen(None, scene(clothed(), (living,)), state)
        motion.capture(initial, (), 100, None, 0)
        current = motion.with_fallen(initial, scene(clothed(), (corpse,)), state)
        self.assertEqual(current.actors, (corpse,))
        body = SpriteCommand('actor:body:one', *material.character(corpse.look),
                             (0,0,96,96), ((0,0,64,96),))
        shadow = replace(body, visual_id='sun-shadow:cast:'+body.visual_id)
        rows = (body, shadow)
        motion.capture(current, rows, 100, None, 1, materials=material)
        self.assertTrue(motion.settle)
        self.assertEqual(motion.animate(rows, 1.1, reduced=True), rows)
        frame = motion.animate(rows, 1.1)
        self.assertNotEqual(frame[0].texture_id, body.texture_id)
        self.assertEqual(frame[0].texture_id, frame[1].texture_id)
        self.assertEqual(frame[0].clip_rects, body.clip_rects)
        motion.capture(replace(current, current_cells=frozenset()), rows, 100, None, 1.2, materials=material)
        self.assertFalse(motion.gait.transitions)
        motion.capture(current, rows, 100, None, 1.3, materials=material)
        self.assertEqual(motion.animate(rows, 1.3), rows)

    def test_timed_rest_uses_actual_sleep_only_for_long_rests(self):
        cue = command_gesture(RestCommand(1, 60))
        for fraction, expected in ((0, 'lie_down'), (.5, 'sleep'), (1, 'wake')):
            self.assertEqual(progress_pose(cue, Pose(), fraction, 5).action, expected)
        self.assertEqual(progress_pose(cue, Pose(action='downed'), .5, 5).action, 'downed')
        self.assertEqual(progress_pose(cue, Pose(), .5, 5, reduced=True), Pose(0,1,'rest',4))
        self.assertEqual(progress_pose(command_gesture(RestCommand(1, 5)), Pose(), .5, .7).action, 'rest')

    def test_live_recovery_record_overrides_activity_until_expiry(self):
        npc = Box(uid='guard', hp=20, alive=True)
        state = Box(combat_recovery={'guard': 12})
        sim = Box(state=state, clock=Box(minute=11))
        with patch('worldseed.presentation.character_models.face_source', return_value=(0, ('guard', clothed()))):
            self.assertEqual(npc_look(sim, npc, npc.uid).pose.action, 'downed')
            sim.clock.minute = 12
            self.assertEqual(npc_look(sim, npc, npc.uid).pose.action, 'idle')
        self.assertEqual(state.combat_recovery, {'guard': 12})

    def test_equipped_human_rig_reaches_exact_held_poses_for_all_bearings(self):
        endings = {'die': 'dead', 'collapse': 'downed', 'rise': 'idle', 'lie_down': 'sleep', 'wake': 'idle'}
        for sex in ('male', 'female'):
            for resident in (True, False):
                look = replace(clothed(sex), resident=resident, player=not resident)
                for action, end in endings.items():
                    for d in DIRECTIONS:
                        steps = set()
                        for phase in range(8):
                            frame = model_surface(pg, replace(look, pose=Pose(*d, action, phase)))
                            self.assertEqual(frame.get_bounding_rect().bottom, 96, (d, action, phase))
                            steps.add(pg.image.tobytes(frame, 'RGBA'))
                        self.assertEqual(len(steps), 8, (sex, resident, action, d))
                        held = model_surface(pg, replace(look, pose=Pose(*d, end)))
                        self.assertEqual(pg.image.tobytes(frame, 'RGBA'), pg.image.tobytes(held, 'RGBA'))

    def test_starter_models_hold_the_final_cell_across_native_and_rig_facings(self):
        for sex in ('male', 'female'):
            look = custom_look(sex, starting_appearance('village'), starting_gear('village'))
            for action, end in (('die', 'dead'), ('collapse', 'downed'), ('lie_down', 'sleep')):
                for d in DIRECTIONS:
                    last = model_surface(pg, replace(look, pose=Pose(*d, action, 7)))
                    held = model_surface(pg, replace(look, pose=Pose(*d, end)))
                    self.assertEqual(pg.image.tobytes(last, 'RGBA'), pg.image.tobytes(held, 'RGBA'),
                                     (sex, action, d))

    def test_encounter_lethal_and_nonlethal_human_hits_have_different_follow_through(self):
        box = pg.Rect(0,0,320,164)
        terminal = Box(screen=pg.Surface(box.size), pg=pg)
        actors = (clothed(), replace(clothed('male'), resident=True, player=False), False, False)
        with patch.object(duel_scene, '_grove', return_value=terminal.screen), \
                patch.object(duel_scene, 'model_surface', wraps=model_surface) as render:
            for dead in (False, True):
                duel_scene.paint(terminal, box, actors, motion='jab', frame=10, landed=True, down=True, dead=dead)
                self.assertEqual(render.call_args.args[1].pose, Pose(-1, 0, 'die' if dead else 'collapse', 6))

    def test_checkpoint_fall_draws_only_cached_world_and_respects_reduced_motion(self):
        viewer = clothed()
        snap = scene(viewer)
        material = GpuMaterialSource(pg)
        body = SpriteCommand('actor:gpu-viewer', *material.character(viewer), (0,0,96,96), ())
        motion = LocalMotion()
        frames = []
        terminal = Box(_local_motion=motion, _snapshot=snap, _world_commands=(body,),
                       _reduced_motion=False, screen=pg.Surface((96,96)), clock=Mock(),
                       pg=Box(event=Mock(), display=Box(flip=lambda: frames.append(terminal._world_commands[0]))))
        motion.capture(snap, (body,), 100, None, 0, materials=material)
        sim = Box(debug=Mock())
        final_moments.play(terminal, sim)
        sim.debug.exception.assert_not_called()
        self.assertEqual(len({frame.texture_id for frame in frames}), 8)
        self.assertEqual(terminal._world_commands, (body,))
        terminal._reduced_motion=True
        final_moments.play(terminal, sim)
        self.assertEqual(len(frames), 8)
        terminal._reduced_motion=False
        terminal.pg.display.flip = Mock(side_effect=pg.error('display unavailable'))
        final_moments.play(terminal, sim)
        sim.debug.exception.assert_called_once()
        self.assertEqual(terminal._world_commands, (body,))

    def test_software_checkpoint_fall_starts_from_unconscious_pose(self):
        viewer = replace(clothed('male'), pose=Pose(1, 0, 'downed'))
        terminal = Box(screen=pg.Surface((320,180)), pg=pg, clock=Mock())
        sim = Box(state=Box(), debug=Mock())
        with patch.object(final_moments, 'player_look', return_value=viewer), \
                patch.object(pg.event, 'pump'), patch.object(pg.display, 'flip') as display:
            final_moments.play(terminal, sim)
        sim.debug.exception.assert_not_called()
        self.assertEqual(display.call_count, 5)
        end = model_surface(pg, replace(viewer, pose=Pose(1, 0, 'dead')), 180)
        expected = pg.Surface(terminal.screen.get_size())
        expected.fill((20, 24, 28))
        expected.blit(end, (70, 0))
        self.assertEqual(pg.image.tobytes(terminal.screen, 'RGB'), pg.image.tobytes(expected, 'RGB'))
