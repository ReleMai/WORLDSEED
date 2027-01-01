"""Rebuild every arrow from the accepted art, including its elemental details."""
from unittest import TestCase

import pygame as pg

from tools.bake_arrow_finishes import ITEMS, PRO, render
from worldseed.systems.arrows import STACKS, STANDARD


class ArrowArt(TestCase):
    def test_stack_icons_are_reproducible_and_readable_in_a_pack(self):
        small = set()
        for iid, (head, tier) in STACKS.items():
            source = pg.image.load((ITEMS if head == 'arrow' else PRO) / (head + '.png'))
            actual = pg.image.load(ITEMS / ('arrow.png' if iid == STANDARD else iid[5:] + '.png'))
            expected = source if iid == STANDARD else render(source, head, tier)
            self.assertEqual(pg.image.tobytes(actual, 'RGBA'), pg.image.tobytes(expected, 'RGBA'), iid)
            self.assertEqual(pg.image.tobytes(actual, 'RGBA')[3::4],
                             pg.image.tobytes(source, 'RGBA')[3::4], iid)
            small.add(pg.image.tobytes(pg.transform.smoothscale(actual, (24, 24)), 'RGBA'))
        self.assertEqual(len(small), len(STACKS))
