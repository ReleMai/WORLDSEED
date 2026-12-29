"""Appearance follows public site and custody records without creating interactions."""
from copy import deepcopy
from types import SimpleNamespace as Box
from unittest import TestCase, skipIf

from worldseed.presentation import cell_gates, portal_art
from worldseed.systems.frontier_sites import SITES
from worldseed.systems.interior_state import InteriorRect

try:
    import pygame as pg
except ImportError:
    pg = None


class FrontierVisualTests(TestCase):
    def test_bars_follow_actual_gap_and_occupancy_read_only(self):
        for function in ("prison","stockade"):
            rooms = (Box(name="Cell A",uid="a",rect=InteriorRect(0,0,3000,4000)),
                     Box(name="Cell B",uid="b",rect=InteriorRect(7000,0,3000,4000)))
            walls = [InteriorRect(x-50,y,100,1500) for y in (0,2500) for x in (3000,7000)]
            plan = Box(function=function,width=10000,building_id="gaol",rooms=rooms,walls=walls)
            captives = {"player":{"site":function, "room":"a"}}
            district = {"sites":{function:"gaol"},"captives":captives}
            sim = Box(settlement_physicalization=Box(active_settlement_ids=("town",)),
                      state=Box(frontier={"town":district}))
            before = deepcopy(sim.state)
            self.assertEqual(cell_gates.visible(sim,plan,lambda x,y:False),())
            self.assertEqual(cell_gates.visible(sim,plan,lambda x,y:True),
                             (("a",(2655,1500,3345,2500),True),("b",(6655,1500,7345,2500),False)))
            self.assertEqual(sim.state,before)
            captives.clear()
            self.assertFalse(cell_gates.visible(sim,plan,lambda x,y:x<5000)[0][-1])

    @skipIf(pg is None,"requires graphics")
    def test_frontier_source_anchors_match_trimmed_painted_leaves(self):
        from worldseed.ui.exterior_view import _anchor_catalog
        catalog = _anchor_catalog()
        for site in SITES:
            with self.subTest(site=site):
                leaf = portal_art.leaf(pg,portal_art.material_for(site),0)
                # The catalog records full-canvas units. Animated leaves are
                # subsurfaces of the artwork cropped to its opaque bounds.
                canvas = leaf.get_abs_parent().get_size()
                anchor = catalog["assets"][site]["door_rect"]
                pixels = tuple(round(n*axis/catalog["units"]) for n,axis in zip(anchor,canvas*2))
                self.assertEqual(pixels,leaf.get_abs_offset()+leaf.get_size())

    @skipIf(pg is None,"requires graphics")
    def test_original_frontages_have_fitted_working_door_leaves(self):
        self.assertEqual(set(SITES),set(portal_art.SITE_LEAVES))
        for site in SITES:
            mat = portal_art.material_for(site)
            shut = portal_art.leaf(pg,mat,0)
            opened = portal_art.leaf(pg,mat,portal_art.FRAMES)
            self.assertEqual(shut.get_size(),opened.get_size())
            self.assertNotEqual(pg.image.tobytes(shut,"RGBA"),pg.image.tobytes(opened,"RGBA"))

    @skipIf(pg is None,"requires graphics")
    def test_bandit_silhouettes_fit_actor_frame(self):
        from worldseed.presentation.character_rig import _outlaw
        for face in range(20):
            figure = _outlaw(pg,face,False)
            self.assertLessEqual(figure.get_width(),92)
            self.assertLessEqual(figure.get_height(),88)
            self.assertGreater(figure.get_height(),50)
