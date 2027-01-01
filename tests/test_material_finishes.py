"""Check finish coverage against the live recipe catalog and actual PNGs."""
import unittest

import pygame as pg

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.material_finishes import color, finish
from worldseed.presentation.visuals import VisualRegistry
from worldseed.systems.crafting_variants import options


class MaterialFinishes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)
        cls.visuals = VisualRegistry.load_default()

    def icon(self, iid):
        return pg.image.load(str(self.visuals.resolve(self.visuals.ref('items', iid))))

    def test_plain_gear_and_unsupported_material_keep_the_source(self):
        source = self.icon('core:iron_sword')
        for key in ('', None, 'mod:unknown'):
            self.assertIs(finish(pg, source, 'core:iron_sword', key), source)
        colors = {color(key) for key in self.registry.materials}
        self.assertEqual(len(colors), len(self.registry.materials))
        self.assertEqual(color('steel'), color('core:steel'))

    def test_every_learnable_material_is_distinct_at_pack_scale(self):
        tested = set()
        for recipe in self.registry.recipes.values():
            tiers = options(recipe, self.registry)
            if not tiers:
                continue
            iid, = recipe.outputs
            source = self.icon(iid)
            before = pg.image.tobytes(source, 'RGBA')
            rendered = set()
            for tier in tiers:
                with self.subTest(item=iid, tier=tier):
                    output = finish(pg, source, iid, 'core:' + tier)
                    self.assertEqual(output.get_size(), source.get_size())
                    pixels = pg.image.tobytes(output, 'RGBA')
                    self.assertEqual(pixels[3::4], before[3::4])
                    self.assertNotEqual(pixels, before)
                    small = pg.transform.smoothscale(output, (24, 24))
                    rendered.add(pg.image.tobytes(small, 'RGBA'))
            self.assertEqual(len(rendered), len(tiers), iid)
            self.assertEqual(pg.image.tobytes(source, 'RGBA'), before)
            tested.add(iid)
        self.assertGreaterEqual(len(tested), 43)

    def test_every_tool_weapon_and_shield_accepts_a_finish(self):
        for iid, item in self.registry.items.items():
            if item.category not in ('tool', 'weapon') and 'shield' not in item.tags:
                continue
            source = self.icon(iid)
            before = pg.image.tobytes(source, 'RGBA')
            for material in ('core:copper', item.material or 'core:fiber'):
                with self.subTest(item=iid, material=material):
                    after = pg.image.tobytes(finish(pg, source, iid, material), 'RGBA')
                    self.assertNotEqual(before, after)
                    self.assertEqual(before[3::4], after[3::4])

    def test_haft_wrap_and_grip_survive_a_metal_upgrade(self):
        for key in ('stone_axe', 'iron_sword', 'bone_awl', 'felling_axe',
                    'crude_knife', 'wooden_spear', 'greataxe'):
            iid = 'core:' + key
            source = self.icon(iid)
            grip = pg.Rect(6, 44, 12, 9)  # Pommel begins at y=53 on Iron Sword.
            self.assertTrue(pg.mask.from_surface(source.subsurface(grip)).count(), key)
            for material in ('core:copper', 'core:bronze', 'core:steel'):
                result = finish(pg, source, iid, material)
                self.assertEqual(pg.image.tobytes(source.subsurface(grip), 'RGBA'),
                                 pg.image.tobytes(result.subsurface(grip), 'RGBA'), key)
                if key == 'iron_sword':
                    for pos in ((6, 53), (7, 53), (8, 53)):
                        self.assertNotEqual(source.get_at(pos), result.get_at(pos))

    def test_wooden_haft_and_metal_head_are_independent(self):
        iid = 'core:felling_axe'
        src = self.icon(iid)
        wood = finish(pg, src, iid, 'core:wood')
        copper = finish(pg, src, iid, 'core:copper')
        steel = finish(pg, src, iid, 'core:steel')
        # A bright cutting edge, a shaded cheek, and the lower wooden grip.
        samples = [(x, y) for x in range(42, 56) for y in range(12, 25)
                   if src.get_at((x, y)).a and src.get_at((x, y)).g > 30]
        self.assertGreater(len(samples), 40)
        self.assertTrue(all(wood.get_at(p) == src.get_at(p) for p in samples))
        self.assertTrue(all(copper.get_at(p).r > copper.get_at(p).b for p in samples))
        self.assertTrue(all(steel.get_at(p).b > steel.get_at(p).r for p in samples))
        light = sorted(samples, key=lambda p: src.get_at(p).g)
        self.assertGreater(steel.get_at(light[-1]).g, steel.get_at(light[0]).g + 50)
