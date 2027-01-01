"""Check the equipped, articulated path even when a painted clip is available."""
from dataclasses import replace
from itertools import product
from unittest import TestCase

import pygame as pg

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.character_rig import Figure
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.player_clips import action_frame, catalog
from worldseed.presentation.player_rig import PlayerFigure
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.presentation.trade_rig import SAW_SPAN, station
from worldseed.presentation.work_art import FOAM
from worldseed.presentation.work_effects import contact
from worldseed.presentation.work_motion import Gesture
from worldseed.systems.appearance import starting_appearance, starting_gear


def cycle(action, sex, direction, resident=False, tool=''):
    origin = 'village' if sex == 'female' else 'wilderness'
    gear = starting_gear(origin)
    if tool:
        gear['hand'] = tool
    base = custom_look(sex,dict(starting_appearance(origin),skin='olive'),gear)
    for phase in range(8):
        pose = Pose(*direction,action,phase,tool)
        look = replace(base,pose=pose,resident=resident,player=not resident,
                       clothes='' if resident else base.clothes)
        f = PlayerFigure(pg,look)
        Figure.draw(f)
        if resident:
            contact(pg,f.image,pose)
        yield f


class WorkshopRetakes(TestCase):
    def test_starter_reed_cast_keeps_a_visible_line_and_float_in_every_direction(self):
        materials = GpuMaterialSource(pg)
        for sex in ('male','female'):
            gear = dict(starting_gear('village'), hand='core:reed_rod')
            base = custom_look(sex, starting_appearance('village'), gear)
            self.assertEqual(set(catalog()[sex]['fish']),set('01234567'))
            for dr, phase in product(DIRECTIONS, range(8)):
                pose = Pose(*dr, 'fish', phase, gear['hand'])
                look = replace(base, pose=pose)
                image = model_surface(pg, look)
                self.assertGreater(pg.mask.from_threshold(image,(229,238,206,223),(1,1,1,1)).count(),
                                   0, (sex,pose))
                self.assertGreater(pg.mask.from_threshold(image,(229,70,43),(1,1,1,1)).count(),
                                   0, (sex,pose))
                self.assertEqual(image.get_bounding_rect().bottom, 96)
                self.assertTrue(materials.character(look)[2] == pg.image.tobytes(image, 'RGBA'))

    def test_live_hands_reuse_the_world_fixture_without_painting_another_stand(self):
        materials = GpuMaterialSource(pg)
        for sex, action, dr in product(('male','female'), ('saw','plane','weave'), DIRECTIONS):
            tool = 'core:tensioned_timber_saw' if action == 'saw' else ''
            base = custom_look(sex, starting_appearance('village'), starting_gear('village'))
            cue = Gesture(action, dr, tool)
            for phase in range(8):
                pose = cue.pose(Pose(), phase)
                self.assertTrue(pose.at_target)
                look = replace(base, pose=pose)
                figure = PlayerFigure(pg, look)
                self.assertIsNone(action_frame(figure.art))
                image = figure.draw()
                self.assertEqual(figure.grips, figure.work.hands)
                self.assertEqual(image.get_bounding_rect().bottom, 96)
                if dr == (1,0):
                    # The former actor-local loom and bench had feet here.
                    leg = image.subsurface((76,84,10,12))
                    self.assertEqual(pg.mask.from_surface(leg).count(), 0, (sex,pose))
                    if action == 'saw' and phase == 4:
                        self.assertGreaterEqual(image.get_bounding_rect().right, 94)
                if dr == (1,1):
                    # A standalone southeast clip still includes its set.
                    demo = replace(look, pose=replace(pose, at_target=False))
                    self.assertIsNotNone(action_frame(PlayerFigure(pg,demo).art))
                    self.assertNotEqual(materials.character(demo)[0], materials.character(look)[0])

    def test_all_headings_keep_feet_planted_under_work_and_cast(self):
        for action, sex, dr, resident in product(('saw','plane','weave','fish'),
                                                ('male','female'),DIRECTIONS,(False,True)):
            with self.subTest(action=action,sex=sex,direction=dr,resident=resident):
                tool = {'fish':'core:reed_rod','saw':'core:tensioned_timber_saw'}.get(action,'')
                figures = list(cycle(action,sex,dr,resident,tool))
                self.assertEqual(len({tuple(shin[1:] for shin in f.shins.values()) for f in figures}),1)
                self.assertGreaterEqual(len({f.neck for f in figures}),3)
                self.assertEqual(len({pg.image.tobytes(f.image,'RGBA') for f in figures}),8)
                for f in figures:
                    self.assertEqual(f.grips,f.work.hands)
                    self.assertEqual(f.image.get_bounding_rect().bottom,96)
                    # Grounding scroll must depend on the soles, never the float.
                    shift = max(0,95-max(toe[1] for _,_,toe in f.shins.values()))
                    if action == 'fish':
                        x,y = f.work.bobber()
                        self.assertEqual(f.image.get_at((x,y+shift))[:3],(229,70,43))
                    else:
                        # The same fixed trestle or loom leg reaches the floor.
                        points = [station(f.work,side*(17 if action=='weave' else 19),26)
                                  for side in (-1,1)]
                        self.assertTrue(any(f.image.get_at((x,y+shift)).a for x,y in points))

    def test_clamped_saw_plane_return_and_shuttle_handoff(self):
        for dr in DIRECTIONS:
            for action in ('plane','weave','saw'):
                frames = list(cycle(action,'male',dr))
                hands = []
                for f in frames:
                    x,y = station(f.work,0,0)
                    hands.append(sorted(((px-x)*f.work.direction,py-y) for px,py in f.grips.values()))
                if action == 'saw':
                    self.assertTrue(all(brace==(21,-3) and left<=2<=left+SAW_SPAN<=brace[0]-5
                                        for (left,_),brace in hands))
                    self.assertGreater(hands[4][0][0]-hands[0][0][0],10)
                elif action == 'plane':
                    self.assertTrue(all(b-a==12 and y==z for (a,y),(b,z) in hands))
                    self.assertEqual([h[0][1] for h in hands[:5]],[-6]*5)
                    self.assertTrue(all(h[0][1]<-6 for h in hands[5:]))
                else:
                    shuttle = [next(x for x,y in h if y==-12) for h in hands]
                    self.assertLess(shuttle[0],-10)
                    self.assertGreater(shuttle[3],10)
                    self.assertEqual(shuttle[7],shuttle[0])

    def test_props_never_shift_the_grounded_boot_off_the_baseline(self):
        for action, sex, dr in product(('mine','till','plant','water','pump','grind','fish'),
                                       ('male','female'),DIRECTIONS):
            for f in cycle(action,sex,dr):
                x,_ = max((toe for _,_,toe in f.shins.values()),key=lambda p:p[1])
                self.assertTrue(any(f.image.get_at((x+dx,95)).a for dx in range(-3,4)),
                                (f.pose,sex))

    def test_fishing_line_tracks_bent_rod_and_float_splashes_only_on_water(self):
        for tool in ('core:reed_rod','core:jointed_fishing_rod','core:spring_tension_fishing_rod'):
            frames = list(cycle('fish','female',(1,0),True,tool))
            tips = [f.work.rod(27) for f in frames]
            self.assertLess(tips[2][1],tips[0][1]-20)
            self.assertGreater(tips[6][0],tips[3][0]+30)
            self.assertLess(frames[3].work.bobber()[0],48)
            self.assertGreater(frames[6].work.bobber()[0],85)
            for i,f in enumerate(frames):
                self.assertGreater(f.image.get_at(tips[i]).a,0)
                self.assertEqual(pg.mask.from_threshold(f.image,FOAM,(1,1,1,1)).count()>0,i in (0,7))
