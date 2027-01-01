"""The displayed item follows its owner and its working material across frames."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

import pygame as pg

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import model_surface, npc_look, player_look
from worldseed.presentation.duel_scene import cast
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.presentation.work_motion import command_gesture, visible_gesture
from worldseed.sim.commands import ClearReadyWeaponCommand, GatherCommand
from worldseed.systems.appearance import starting_appearance, starting_gear
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.resources import FeatureView, ResourceSystem
from worldseed.systems.state import LivingWorldState, NPCState


SWORD = 'core:iron_sword'
AXE = 'core:felling_axe'
SHIELD = 'core:iron_heater_shield'


class EquippedFinishes(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState(player_equipment=starting_gear('village'),
                                      player_appearance=starting_appearance('village'))
        self.artifacts = ArtifactSystem(self.state, self.registry, b'finishes')
        self.sim = SimpleNamespace(state=self.state, registry=self.registry,
                                   seed=b'finishes', clock=SimpleNamespace(minute=700))

    def make(self, iid, material, owner='player', quality=72):
        return self.artifacts.create(iid, 'maker', 0, quality, material, owner=owner, origin='craft')

    def equip(self, iid):
        weapon = self.registry.items[iid].weapon_damage
        self.state.player_readied_weapon = iid if weapon else ''
        self.state.player_held_tool = '' if weapon else iid

    def assert_finishes(self, a, b, pose):
        left, right = (model_surface(pg, replace(actor, pose=pose)) for actor in (a, b))
        pixels = [pg.image.tobytes(s, 'RGBA') for s in (left, right)]
        self.assertEqual(pixels[0][3::4], pixels[1][3::4], pose)
        self.assertTrue(pixels[0] != pixels[1], (a.sex, a.gear, pose))

    def test_both_bodies_all_headings_keep_contact_and_distinct_finishes(self):
        for iid, action in ((SWORD,'strike'), (AXE,'chop')):
            self.equip(iid)
            piece = self.make(iid, 'core:copper')
            for sex in ('male','female'):
                self.state.player_sex = sex
                piece.material = 'core:copper'
                copper = player_look(self.state)
                piece.material = 'core:steel'
                steel = player_look(self.state)
                self.assertEqual(copper.material(), 'core:copper')
                self.assertEqual(steel.material(), 'core:steel')
                for dx, dy in DIRECTIONS:
                    for pose in (Pose(dx, dy), Pose(dx, dy, 'walk', 3),
                                 Pose(dx, dy, action, 4, iid if action == 'chop' else '')):
                        self.assert_finishes(copper, steel, pose)
                    if iid == SWORD:
                        self.assert_finishes(copper, steel, Pose(dx, dy, 'draw_weapon', 4))
                        self.assert_finishes(copper, steel, Pose(dx, dy, 'duel_thrust', 6))

    def test_clearing_readied_weapon_retains_material_until_sheathed(self):
        self.equip(SWORD)
        self.make(SWORD, 'core:bronze')
        previous = player_look(self.state)
        self.state.player_readied_weapon = ''
        for term in (SimpleNamespace(_snapshot=SimpleNamespace(viewer_look=previous)),
                     SimpleNamespace(_visible_hand=SWORD, _visible_hand_material='core:bronze')):
            gesture = visible_gesture(term, ClearReadyWeaponCommand(1), self.sim)
            pose = gesture.pose(Pose(), 2)
            self.assertEqual((pose.implement, pose.material), (SWORD, 'core:bronze'))
            self.assertEqual(replace(player_look(self.state), pose=pose).material(), 'core:bronze')

    def test_worn_shield_uses_explicit_uid_and_gpu_cache_keeps_previous_pixels(self):
        self.state.player_equipment['offhand'] = SHIELD
        copper = self.make(SHIELD, 'core:copper', quality=20)
        steel = self.make(SHIELD, 'core:steel', quality=99)
        textures = GpuMaterialSource(pg)
        self.assertFalse(player_look(self.state).material('offhand'))
        self.state.player_equipped_artifacts['offhand'] = copper.uid
        prior = player_look(self.state)
        self.assertEqual(prior.material('offhand'), 'core:copper')
        original = textures.character(prior)
        self.state.player_equipped_artifacts['offhand'] = steel.uid
        before = self.state.to_dict()
        changed = player_look(self.state)
        self.assertEqual(changed.material('offhand'), 'core:steel')
        self.assertNotEqual(original[0], textures.character(changed)[0])
        self.assertEqual(original, textures.character(prior))
        for direction in DIRECTIONS:
            self.assert_finishes(prior, changed, Pose(*direction, 'shield_block', 4))
        self.assertEqual(self.state.to_dict(), before)

    def test_work_gesture_keeps_selected_tool_after_a_hand_change(self):
        self.sim.resources = ResourceSystem(self.state, self.registry, self.sim.seed, None)
        self.sim.player_id = 1
        for tool, target, action in ((AXE, 'core:oak_tree', 'chop'),
                                     ('core:iron_pick', 'core:surface_boulder', 'mine'),
                                     ('core:tensioned_timber_saw', 'core:oak_tree', 'saw')):
            self.equip(tool)
            piece = self.make(tool, 'core:copper')
            inv = Inventory({tool: 1})
            self.sim.entities = SimpleNamespace(get=lambda *_: inv)
            cue = command_gesture(GatherCommand(1,1,0), (0,0,0), FeatureView(target),
                                  self.registry, self.sim)
            self.equip(SWORD)
            piece.material = 'core:steel'
            pose = cue.pose(Pose(), 3)
            self.assertEqual((pose.action,pose.implement,pose.material), (action,tool,'core:copper'))
            copper = replace(player_look(self.state), pose=pose)
            steel = replace(copper, pose=replace(pose, material='core:steel'))
            self.assertTrue(pg.image.tobytes(model_surface(pg, copper), 'RGBA') !=
                            pg.image.tobytes(model_surface(pg, steel), 'RGBA'))

    def test_workshop_props_follow_matching_implements_only(self):
        for item, action in (('wood_plane', 'plane'), ('claw_hammer', 'craft'),
                             ('barbed_fishing_trident', 'spear'), ('wood_rod', 'fish')):
            iid = 'core:' + item
            self.equip(iid)
            piece = self.make(iid, 'core:copper')
            copper = player_look(self.state)
            piece.material = 'core:steel'
            steel = player_look(self.state)
            self.assert_finishes(copper, steel, Pose(1,0,action,3))
            # A held hammer cannot tint a sawing fixture or the moving saw.
            pose = Pose(1,0,'saw',3,at_target=True)
            frames = [model_surface(pg, replace(look,pose=pose)) for look in (copper,steel)]
            self.assertEqual(*[pg.image.tobytes(frame, 'RGBA') for frame in frames])

    def test_duel_hand_and_npc_sidearm_resolve_owner_independently(self):
        npc = NPCState('smith', 'Fae', 30, 'blacksmith', [], 0, 0, 0, '', '', sex='female')
        npc.equipment.update(hand=AXE, sidearm=SWORD)
        self.make(SWORD, 'core:iron', npc.uid)
        self.make(AXE, 'core:bronze', npc.uid)
        self.make(SWORD, 'core:steel')
        self.equip(AXE)
        idle = npc_look(self.sim, npc, npc.uid)
        self.assertEqual(idle.material(), 'core:bronze')
        self.assertEqual(idle.material('sidearm'), 'core:iron')
        hero, foe, _, _ = cast(self.sim, npc, SWORD)
        self.assertEqual(hero.material(), 'core:steel')
        self.assertEqual(foe.material(), 'core:bronze')
        guard = npc_look(self.sim, npc, npc.uid, activity='guard')
        self.assertEqual(guard.material(), 'core:iron')
        self.assertEqual(dict(guard.gear)['hand'], SWORD)
