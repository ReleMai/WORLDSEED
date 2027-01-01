"""Check fitted armor against the live item catalog and actor renderers."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import model_surface, player_look
from worldseed.presentation.field_gear import artwork
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.systems.appearance import starting_appearance, starting_gear
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.gear_traits import METALS, supports_metal
from worldseed.systems.state import LivingWorldState


def pixels(image):
    return pg.image.tobytes(image, 'RGBA')


class ArmorFinishes(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState(player_equipment=starting_gear('village'),
                                      player_appearance=starting_appearance('village'))
        self.art = ArtifactSystem(self.state, self.registry, b'armor')

    def piece(self, iid, metal, quality=75):
        return self.art.create(iid, 'player', 0, quality, metal, owner='player', origin='craft')

    def test_worn_uid_wins_over_better_pack_item_and_keeps_gpu_snapshot(self):
        cache = GpuMaterialSource(pg)
        for key in ('iron_helmet', 'iron_lamellar_vest', 'plated_mining_gauntlets', 'steel_tower_shield'):
            iid = 'core:' + key
            slot = self.registry.items[iid].equip_slot
            self.state.player_equipment[slot] = iid
            copper = self.piece(iid, 'core:copper', 10)
            steel = self.piece(iid, 'core:steel', 99)
            self.assertFalse(player_look(self.state).material(slot))
            self.state.player_equipped_artifacts[slot] = copper.uid
            first = player_look(self.state)
            self.assertEqual(first.material(slot), copper.material)
            original = cache.character(first)
            self.state.player_equipped_artifacts[slot] = steel.uid
            before = self.state.to_dict()
            changed = player_look(self.state)
            self.assertEqual(changed.material(slot), steel.material)
            self.assertNotEqual(original[2], cache.character(changed)[2])
            self.assertEqual(original, cache.character(first))
            self.assertEqual(before, self.state.to_dict())

    def test_inventory_colors_keep_trim_and_ink(self):
        for item in self.registry.items.values():
            if item.category != 'armor' or not supports_metal(item):
                continue
            source = pixels(artwork(pg, item.id))
            versions = set()
            for material in METALS:
                image = artwork(pg, item.id, material)
                self.assertEqual(source[3::4], pixels(image)[3::4], item.id)
                versions.add(pixels(pg.transform.smoothscale(image, (24, 24))))
            self.assertEqual(len(versions), len(METALS), item.id)
            self.assertEqual(source, pixels(artwork(pg, item.id)))
        for iid in ('core:iron_helmet', 'core:steel_tower_shield', 'core:plated_mining_gauntlets'):
            original = artwork(pg, iid)
            steel = artwork(pg, iid, 'core:steel')
            trim = [(x,y) for x in range(original.get_width()) for y in range(original.get_height())
                    if (c := original.get_at((x,y))).a and c.r - c.g > 60]
            self.assertTrue(trim)
            self.assertTrue(all(original.get_at(pos) == steel.get_at(pos) for pos in trim), iid)

    def test_redrawn_brass_and_leather_remain_visible_on_all_metals(self):
        for iid in ('core:marshal_plate', 'core:steel_helmet', 'core:plated_mining_gauntlets'):
            source = artwork(pg, iid)
            trim = {(x, y): c for y in range(source.get_height()) for x in range(source.get_width())
                    if (c := source.get_at((x, y))).a and c.r - c.b > 40}
            self.assertTrue(trim, iid)
            for metal in METALS:
                icon = artwork(pg, iid, metal)
                self.assertTrue(all(icon.get_at(p) == c for p, c in trim.items()), (iid, metal))

    def test_armor_finishes_survive_both_rigs_in_eight_directions(self):
        for item in self.registry.items.values():
            if item.category != 'armor' or not supports_metal(item):
                continue
            slot = item.equip_slot
            self.state.player_equipment = {**starting_gear('village'), slot: item.id}
            a, b = (self.piece(item.id, metal) for metal in ('core:copper', 'core:steel'))
            for sex in ('male', 'female'):
                self.state.player_sex = sex
                self.state.player_equipped_artifacts = {slot: a.uid}
                copper = player_look(self.state)
                self.state.player_equipped_artifacts = {slot: b.uid}
                steel = player_look(self.state)
                for dx,dy in DIRECTIONS:
                    for action, phase in (('idle', -1), ('walk', 3), ('shield_block', 4), ('duel_swing', 6)):
                        pose = Pose(dx, dy, action, phase)
                        frames = [pixels(model_surface(pg, replace(look, pose=pose))) for look in (copper, steel)]
                        self.assertTrue(frames[0] != frames[1], (item.id, sex, pose))
                        self.assertEqual(frames[0][3::4], frames[1][3::4], (item.id, sex, pose))

    def test_one_glove_survives_work_tool_redraw(self):
        iid = 'core:leather_glove'
        self.state.player_equipment['left_hand'] = iid
        looks = []
        for material in ('core:leather', 'core:fiber'):
            self.state.player_equipped_artifacts['left_hand'] = self.piece(iid, material).uid
            looks.append(player_look(self.state))
        for dx, dy in DIRECTIONS:
            pose = Pose(dx, dy, 'chop', 4, 'core:felling_axe')
            a, b = [pixels(model_surface(pg, replace(look, pose=pose))) for look in looks]
            self.assertTrue(a != b, pose)
