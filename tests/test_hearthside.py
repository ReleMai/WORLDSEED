"""Starter garments follow the equipped survivor through creation and play."""
from dataclasses import replace
from unittest import TestCase

import pygame as pg

from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import character_surface, custom_look, model_surface, player_look
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.player_sprites import BOOT, DIRECTIONS, Wardrobe, plate, sheet
from worldseed.systems import night_start
from worldseed.systems.appearance import (
    APPEARANCE_CHOICES, STARTING_CLOTHES, default_appearance, starting_appearance, starting_gear,
)
from worldseed.systems.state import LivingWorldState
from worldseed.ui.new_world import Draft


def pixels(surface):
    return pg.image.tobytes(surface, "RGBA")


class HearthsideTests(TestCase):
    def test_three_native_outfits_match_all_source_cells_and_removable_slots(self):
        source = GpuMaterialSource(pg)
        for origin, style, native in (("village", "hearth", "teal"),
                                      ("wilderness", "forester", "pine"),
                                      ("capital", "watch", "indigo")):
            with self.subTest(origin=origin):
                self.check_outfit(origin, style, native, source)

    def check_outfit(self, origin, style, native, source):
        # A loose pixel on the face or sole can repaint hair or a removed boot.
        layers = {style + "_breeches": (36, 89),
                  style + "_boots": (60 if style == "forester" else 65, 96),
                  style + "_tunic": (17, 66)}
        appearance = starting_appearance(origin)
        self.assertEqual(appearance["tunic"], native)
        for sex in ("male", "female"):
            for name in layers:
                self.assertEqual(sheet(pg, sex, name).get_size(), (768, 864))
            look = custom_look(sex, appearance, starting_gear(origin))
            for col, direction in enumerate(DIRECTIONS):
                for name in layers:
                    steps = {pixels(plate(pg, sex, col, row, name)) for row in range(1, 9)}
                    self.assertEqual(len(steps), 8, (sex, direction, name))
                for row in range(9):
                    pose = Pose(*direction, "walk" if row else "idle", row-1)
                    suited = replace(look, pose=pose)
                    expected = Wardrobe(pg, suited).body()
                    for name, (top, bottom) in layers.items():
                        cell = plate(pg, sex, col, row, name)
                        bounds = cell.get_bounding_rect()
                        self.assertTrue(top <= bounds.top < bounds.bottom <= bottom,
                                        (sex, col, row, name, bounds))
                        expected.blit(cell, (0, 0))
                    self.assertEqual(pixels(model_surface(pg, suited)), pixels(expected))
                    self.assertEqual(source.character(suited)[2], pixels(expected))
                    self.assertEqual(expected.get_bounding_rect().bottom, 96)
                    self.assertEqual(len(pg.mask.from_surface(expected).connected_components(10)), 1,
                                     (sex, col, row))
                    for slot, _ in look.gear:
                        reduced = replace(suited, gear=tuple(p for p in look.gear if p[0] != slot))
                        self.assertTrue(pixels(model_surface(pg, reduced)) != pixels(expected),
                                        (sex, col, row, slot))
                    expected.blit(plate(pg, sex, col, row, "top"), (0, 0))
                    armoured = replace(suited, gear=look.gear + (("body", "core:leather_vest"),))
                    self.assertEqual(pixels(model_surface(pg, armoured)), pixels(expected))

    def test_creator_preserves_origin_dye_and_saved_gear(self):
        for sex in ("male", "female"):
            cuts = set()
            for origin in STARTING_CLOTHES:
                draft = Draft(sex=sex, origin=origin)
                gear = starting_gear(origin)
                portraits = set()
                for dye in APPEARANCE_CHOICES["tunic"]:
                    draft.cycle("tunic", 1, exact=dye)
                    image = character_surface(pg, sex, draft.appearance, gear)
                    self.assertEqual(image.get_size(), (128, 192))
                    portraits.add(pixels(image))
                    if dye == "teal":
                        cuts.add(pixels(image))
                self.assertEqual(len(portraits), len(APPEARANCE_CHOICES["tunic"]), (sex, origin))
                draft.cycle("tunic", 1, exact="ochre")
                state = LivingWorldState(player_sex=sex, player_origin=origin,
                                         player_appearance=draft.appearance, player_equipment=gear)
                saved = state.to_dict()
                self.assertEqual(validate_sim_state(saved), [])
                restored = LivingWorldState.from_dict(saved)
                self.assertEqual(restored.player_appearance["tunic"], "ochre")
                self.assertEqual(player_look(restored), player_look(state))
                self.assertEqual(state.to_dict(), saved)
            self.assertEqual(len(cuts), len(STARTING_CLOTHES))

    def test_dye_changes_the_fabric_but_keeps_warm_trim(self):
        for sex in ("male", "female"):
            for origin in ("village", "wilderness", "capital"):
                appearance = dict(starting_appearance(origin), tunic="wine")
                art = Wardrobe(pg, custom_look(sex, appearance, starting_gear(origin)))
                native = art.layer(art.style + "_tunic")
                dyed = pg.Surface((96, 96), pg.SRCALPHA)
                art.wear(dyed, "body")
                trim = changed = 0
                for y in range(96):
                    for x in range(96):
                        before = native.get_at((x, y))
                        if not before.a:
                            continue
                        after = dyed.get_at((x, y))
                        if before.r > before.b + 45 and before.g > before.b + 10:
                            self.assertEqual(after, before, (sex, origin, x, y))
                            trim += 1
                        changed += before != after
                self.assertGreater(trim, 0)
                self.assertGreater(changed, trim)

    def test_empty_night_residents_and_walking_boot_stay_independent(self):
        for sex in ("male", "female"):
            draft = Draft(origin=night_start.ORIGIN, sex=sex)
            bare = custom_look(sex, draft.appearance, starting_gear(draft.origin), base_layer=True)
            self.assertEqual(pixels(model_surface(pg, bare)), pixels(plate(pg, sex, 0, 0, "body")))
            boots = replace(bare, gear=(("left_foot", BOOT), ("right_foot", BOOT)))
            expected = model_surface(pg, bare).copy()
            expected.blit(plate(pg, sex, 0, 0, "shoes"), (0, 0))
            self.assertEqual(pixels(model_surface(pg, boots)), pixels(expected))
            villager = custom_look(sex, default_appearance(), starting_gear("village"))
            resident = replace(villager, player=False, resident=True)
            resident_art = Wardrobe(pg, resident)
            shirt = pg.Surface((96, 96), pg.SRCALPHA)
            resident_art.wear(shirt, "body")
            self.assertEqual(pixels(shirt), pixels(resident_art.layer("town_linen", resident.tunic)))
            self.assertNotEqual(pixels(model_surface(pg, resident)), pixels(model_surface(pg, villager)))
