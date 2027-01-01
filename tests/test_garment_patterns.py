"""Worn gear is built on isolated motion layers, never on an inventory thumbnail."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.player_sprites import DIRECTIONS, Wardrobe, sheet
from worldseed.systems.appearance import starting_appearance, starting_gear
from worldseed.systems.gear_traits import METALS, supports_metal


OUTFITS = (
    'steel_helmet marshal_plate plated_mining_gauntlets shin_guard walking_boot',
    'crafted_helmet iron_lamellar_vest leather_leggings leather_bracers',
    'bark_lined_forester_hood hardened_leather_cuirass layered_hunter_bracers reinforced_gaiters',
    'pasture_winter_coat wool_lined_mitts layered_winter_trousers woven_scarf',
    'layered_paper_cap layered_paper_coat leather_sash',
    'padded_mining_cap leather_vest riveted_work_gloves',
    'padded_coif quilted_jerkin forearm_wrap',
    'leather_hood patched_jerkin leather_glove',
    'sailcloth_travel_coat',
    'felt_cap linen_shirt canvas_trousers hide_shoe',
)


def pixels(frame):
    return pg.image.tobytes(frame, 'RGBA')


class GarmentPatterns(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = ContentRegistry.load(DATA_DIR).items

    def outfit(self, group, sex):
        gear = starting_gear('village')
        for short in group.split():
            item = self.items['core:' + short]
            gear[item.equip_slot] = item.id
            if item.equip_slot == 'left_foot':
                gear['right_foot'] = item.id
        return custom_look(sex, starting_appearance('capital' if sex == 'male' else 'village'), gear)

    def test_eight_bearings_keep_complete_silhouettes(self):
        self.assertEqual(len(set(' '.join(OUTFITS).split())), 34)
        for group in OUTFITS:
            for sex in ('male', 'female'):
                look = self.outfit(group, sex)
                for dx, dy in DIRECTIONS:
                    for action, phase in (('idle', -1), ('walk', 2), ('walk', 5), ('duel_swing', 6)):
                        pose = Pose(dx, dy, action, phase)
                        frame = model_surface(pg, replace(look, pose=pose))
                        bounds = frame.get_bounding_rect()
                        context = (group, sex, pose)
                        self.assertEqual(bounds.bottom, 96, context)
                        self.assertTrue(0 < bounds.left < bounds.right < 96, context)
                        self.assertEqual(len(pg.mask.from_surface(frame).connected_components(10)), 1, context)

    def test_layer_finishes_preserve_each_moving_cut_and_its_source(self):
        for sex in ('male', 'female'):
            for group in OUTFITS[:2]:
                look = self.outfit(group, sex)
                for col, direction in enumerate(DIRECTIONS):
                    pose = Pose(*direction, 'walk', 4)
                    for slot, iid in look.gear:
                        if not supports_metal(self.items[iid]) or slot == 'head':
                            continue  # These two helmets use the articulated head, tested on the full figure.
                        layer = 'top' if slot == 'body' else 'plated_mining_gauntlets'
                        original = sheet(pg, sex, layer).subsurface((96*col, 96*5, 96, 96))
                        before = pixels(original)
                        versions = set()
                        for metal in METALS:
                            art = Wardrobe(pg, replace(look, pose=pose, finishes=((slot, metal),)))
                            finished = pixels(art.garment(slot, layer))
                            self.assertEqual(finished[3::4], before[3::4], (sex, pose, iid, metal))
                            versions.add(finished)
                        self.assertEqual(len(versions), len(METALS))
                        self.assertEqual(pixels(original), before)
