"""Shared player plates, live slots and phase-dependent actor art."""
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import pygame as pg

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface, player_look
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.local_motion import LocalMotion, STRIKE_SECONDS
from worldseed.presentation.player_sprites import BOOT, DIRECTIONS, KIT, Wardrobe, plate
from worldseed.presentation.work_motion import CYCLES
from worldseed.sim.commands import EquipCommand, UnequipCommand
from worldseed.systems.appearance import default_appearance
from worldseed.systems.state import LivingWorldState

OUTFIT = {slot: item for slot, (_,item) in KIT.items()}
OUTFIT.update(left_foot=BOOT, right_foot=BOOT)


def pixels(s):
    return pg.image.tobytes(s, 'RGBA')


class PlayerMotionTests(TestCase):
    def test_fitted_tops_keep_their_own_cut_while_walking(self):
        for sex in ('male', 'female'):
            for item, layer in (('core:alder_robe', 'civic_doublet'),
                                ('core:quilted_jerkin', 'quilted_jerkin')):
                look = custom_look(sex, default_appearance(), {'body': item})
                for col, direction in enumerate(DIRECTIONS):
                    steps = set()
                    for row in range(9):
                        pose = Pose(*direction, 'walk' if row else 'idle', row-1)
                        art = Wardrobe(pg, replace(look, pose=pose))
                        frame = pg.Surface((96, 96), pg.SRCALPHA)
                        art.wear(frame, 'body')
                        self.assertEqual(pixels(frame), pixels(plate(pg, sex, col, row, layer)))
                        bounds = frame.get_bounding_rect()
                        self.assertGreater(bounds.width, 8)
                        self.assertLessEqual(bounds.bottom, 72)
                        if row:
                            steps.add(pixels(frame))
                    self.assertGreater(len(steps), 4, (sex, item, direction))

    def test_boot_removal_and_glove_coverage_across_the_stride(self):
        for sex in ('male', 'female'):
            for col, direction in enumerate(DIRECTIONS):
                for row in range(9):
                    for layer, limit in (('bottoms', 89), ('watch_mail', 72)):
                        self.assertLessEqual(plate(pg, sex, col, row, layer).get_bounding_rect().bottom,
                                             limit, (sex, direction, row, layer))
                    sleeves = pg.mask.from_surface(plate(pg, sex, col, row, 'arms'), 0)
                    gloves = pg.mask.from_surface(plate(pg, sex, col, row, 'plated_mining_gauntlets'), 0)
                    for arm in sleeves.connected_components(15):
                        self.assertGreaterEqual(arm.overlap_area(gloves, (0, 0)), arm.count() / 4,
                                                (sex, direction, row))

    def test_trail_run_uses_registered_layers_or_keeps_the_complete_rig(self):
        source = GpuMaterialSource(pg)
        for sex in ('male', 'female'):
            base = custom_look(sex, default_appearance(), {})
            kit = (('body', 'core:quilted_jerkin'),)
            for col, direction in enumerate(DIRECTIONS):
                phases = set()
                for row in range(8):
                    plain = replace(base, pose=Pose(*direction, 'sprint', row))
                    dressed = replace(plain, gear=kit)
                    expected = plate(pg, sex, col, row, 'run_body').copy()
                    self.assertEqual(pixels(model_surface(pg, plain)), pixels(expected))
                    expected.blit(plate(pg, sex, col, row, 'run_quilted_jerkin'), (0, 0))
                    self.assertEqual(expected.get_bounding_rect().bottom, 96)
                    self.assertNotEqual(pixels(model_surface(pg, plain)), pixels(expected))
                    self.assertEqual(pixels(model_surface(pg, dressed)), pixels(expected))
                    self.assertEqual(source.character(dressed)[2], pixels(expected))
                    phases.add(pixels(expected))
                self.assertEqual(len(phases), 8, (sex, direction))
            for change in (dict(gear=kit + (('hand', 'core:iron_sword'),)),
                           dict(gear=(('right_foot', BOOT),)), dict(hair='waves'),
                           dict(skin=(100, 70, 55)), dict(scar='chin'), dict(cargo='wood'),
                           dict(resident=True, player=False)):
                self.assertIsNone(Wardrobe(pg, replace(dressed, **change)).trail_run())

    def test_plates_follow_the_walk_and_can_be_removed_one_at_a_time(self):
        for sex in ('male', 'female'):
            for col, direction in enumerate(DIRECTIONS):
                layers = ('bottoms','shoes','top','waist','arms','head')
                for name in layers:
                    moving = {pixels(plate(pg,sex,col,r,name)) for r in range(1,9)}
                    self.assertGreater(len(moving),1,(sex,direction,name))
                for row in range(9):
                    pose = Pose(*direction, 'walk' if row else 'idle', row-1)
                    look = replace(custom_look(sex,default_appearance(),{}), pose=pose)
                    base = model_surface(pg,look)
                    with self.subTest(sex=sex, direction=direction, row=row):
                        self.assertEqual(pixels(base),pixels(plate(pg,sex,col,row,'body')))
                        expected = base.copy()
                        for layer in layers:
                            cell = plate(pg,sex,col,row,layer)
                            self.assertTrue(cell.get_bounding_rect().width, layer)
                            expected.blit(cell,(0,0))
                        full = replace(look,gear=tuple(OUTFIT.items()))
                        self.assertEqual(pixels(model_surface(pg,full)), pixels(expected))
                        self.assertEqual(expected.get_bounding_rect().bottom,96)
                        for slot in OUTFIT:
                            part = replace(full,gear=tuple(p for p in full.gear if p[0]!=slot))
                            self.assertTrue(pixels(model_surface(pg,part)) != pixels(expected),slot)
                        self.assertEqual(pixels(base),pixels(plate(pg,sex,col,row,'body')))

    def test_mixed_gear_stays_attached_to_walking_models(self):
        for gear in (dict(OUTFIT,hand='core:iron_sword',offhand='core:steel_tower_shield'),
                     {'hand':'core:short_bow'}, {'right_foot':BOOT}):
            for sex in ('male','female'):
                look = custom_look(sex,default_appearance(),gear)
                for direction in DIRECTIONS:
                    for phase in range(8):
                        pose = Pose(*direction,'walk',phase)
                        image = model_surface(pg,replace(look,pose=pose))
                        self.assertEqual(len(pg.mask.from_surface(image).connected_components(10)),1,
                                         (gear,sex,pose))

    def test_equipment_commands_update_a_live_stride_without_extra_items(self):
        reg = ContentRegistry.load(DATA_DIR)
        with TemporaryDirectory() as tmp, closing(
                build_fixture('camp',reg,Path(tmp),width=640,height=480)) as scene:
            sim = scene.sim
            inv = sim.entities.get(sim.player_id, Inventory)
            materials = GpuMaterialSource(pg)
            def sample():
                look = replace(player_look(sim.state),pose=Pose(1,1,'walk',2))
                texture = materials.character(look)
                self.assertEqual(texture[2],pixels(model_surface(pg,look)))
                return texture[0]
            seen = [sample()]
            for slot,item in OUTFIT.items():
                inv.add(item,1)
                sim.execute(EquipCommand(sim.player_id,item,slot))
                self.assertEqual(sim.state.player_equipment[slot],item)
                self.assertNotIn(sample(),seen)
                seen.append(sample())
            saved = sim.state.to_dict()
            restored = LivingWorldState.from_dict(saved)
            self.assertEqual(player_look(restored),player_look(sim.state))
            for slot in reversed(OUTFIT):
                sim.execute(UnequipCommand(sim.player_id,slot))
                seen.pop()
                self.assertEqual(sample(),seen[-1])
            self.assertEqual(inv.count(BOOT),2)

    def test_action_clips_remain_planted_and_independent_of_simulation(self):
        cycles = (*CYCLES, 'walk','sprint','stalk','crouch','guard','aim','strike',
                  'duel_swing','duel_kick','duel_shot','duel_hit','duel_evade','duel_overhead',
                  'duel_thrust','duel_jab')
        for sex in ('male','female'):
            look = custom_look(sex,default_appearance(),OUTFIT)
            for action in cycles:
                frames = set()
                for phase in range(12 if action.startswith('duel_') else 8):
                    frame = model_surface(pg,replace(look,pose=Pose(1,1,action,phase)))
                    self.assertEqual(frame.get_size(),(96,96))
                    self.assertEqual(frame.get_bounding_rect().bottom,96)
                    frames.add(pixels(frame))
                self.assertGreaterEqual(len(frames),5,(sex,action))
            self.assertEqual(dict(look.gear),OUTFIT)

    def test_live_strike_progresses_then_releases_the_player(self):
        motion = LocalMotion()
        motion.viewer_id = 'actor:gpu-viewer'
        motion.attack_until = STRIKE_SECONDS
        def sample(t):
            return motion._pose(motion.viewer_id,Pose(),t,None)
        self.assertEqual(sample(.001).phase,0)
        self.assertEqual(sample(STRIKE_SECONDS-.001).phase,7)
        self.assertEqual(sample(STRIKE_SECONDS),Pose())
