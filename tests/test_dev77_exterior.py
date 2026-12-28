"""Whole public exteriors, edge-of-sight sprites and independent fixture art."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from worldseed.presentation.fixture_art import fixture_source
from worldseed.presentation.gpu_buildings import PreparedBuildingShell
from worldseed.presentation.gpu_objects import PreparedObject, object_source
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource, prepare_gpu_frame
from worldseed.presentation.visuals import VisualRegistry
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.presentation.worldspace_adapter import PreparedActor
from worldseed.presentation.yard_art import join_rails
from worldseed.systems.building_shells import BuildingShell


class ExteriorTests(TestCase):
    def setUp(self):
        try:
            import pygame
        except ImportError:
            self.skipTest('optional pygame unavailable')
        self.visuals = VisualRegistry.load_default()
        self.materials = GpuMaterialSource(pygame, visuals=self.visuals)
        self.camera = WorldCamera(WorldFoot(.5,.5),320,320,32)

    def frame(self, species, **changes):
        tree = SimpleNamespace(feature_id=species,stage='mature')
        args = dict(camera=self.camera, viewer=WorldFoot(-1.5,.5),
            terrain_by={(0,0,0):'core:grass'}, visible_cells={(0,0,0)},
            discovered_cells=set(), resource_by={(0,0,0):(tree,None), (1,0,0):(tree,None)},
            resource_style=lambda fid:{}, materials=self.materials,
            resource_defs={species:SimpleNamespace(tags=('tree',),blocks_movement=True)})
        args.update(changes)
        return prepare_gpu_frame(**args)

    def test_one_seen_root_owns_a_full_crown_across_unknown_ground(self):
        textures=set()
        for species in ('oak','pine','willow','birch'):
            with self.subTest(species=species):
                frame=self.frame(f'core:{species}_tree')
                crown, = (c for c in frame.scenery if c.visual_id.endswith(':crown'))
                trunk, = (c for c in frame.scenery if c.visual_id.endswith(':base'))
                textures.add(crown.texture_id)
                self.assertEqual(crown.bounds,trunk.bounds)
                self.assertEqual(crown.clip_rects,(crown.bounds,))
                self.assertIsNone(crown.sight_mask)
                self.assertTrue(crown.precipitation_cover)
                self.assertGreater(sum(a>64 for a in crown.rgba[3::4]),1000)
                self.assertEqual(len(frame.ground),1)
                self.assertFalse(any(c.visual_id.startswith('feature:0:1:') for c in frame.scenery))
        self.assertEqual(len(textures),4)

    def test_seen_rampart_retains_parapet_without_showing_the_ground_behind(self):
        row = PreparedObject('piece:wall','settlement_piece','core:town_rampart',
                             WorldFoot(.5,.9), 1.01, 1.69)
        for remembered in (False, True):
            frame = self.frame('core:oak_tree', resource_by={}, discovered_cells={(0,0,0)},
                               visible_cells=set() if remembered else {(0,0,0)},
                               objects=() if remembered else (row,),
                               remembered_objects=(row,) if remembered else ())
            wall, = (c for c in frame.scenery if c.visual_id.endswith('object:piece:wall'))
            self.assertEqual(remembered, wall.remembered)
            self.assertIsNone(wall.sight_mask)
            self.assertEqual((wall.bounds,), wall.clip_rects)
            self.assertEqual(1, len(frame.ground))

    def test_remembered_tree_has_complete_art_without_live_weather_or_target(self):
        tree=SimpleNamespace(feature_id='core:willow_tree',stage='mature')
        frame=self.frame(tree.feature_id,visible_cells=set(),discovered_cells={(0,0,0)},
            remembered_resources=(((0,0,0),tree),))
        crown, = (c for c in frame.scenery if c.visual_id.endswith(':crown'))
        self.assertTrue(crown.remembered)
        self.assertEqual(crown.clip_rects,(crown.bounds,))
        self.assertFalse(crown.precipitation_cover or crown.sway_px or crown.fade_radius)
        self.assertEqual(frame.visible_ground_cells,0)

    def test_whole_actor_above_roof_and_crown_only_from_a_public_foot(self):
        shell=BuildingShell('house','','residence','core:house',
            ((0,-1),(1,-1),(0,-2),(1,-2)), (0,-1),'door',0,'rectangular',(0,-2,1,-1))
        facade=PreparedBuildingShell(shell,frozenset({(0,-1,0)}))
        npc=PreparedActor('seen','core:npc',WorldFoot(.5,.5),True)
        hidden=replace(npc,uid='hidden',foot=WorldFoot(.5,-.5))
        frame=self.frame('core:oak_tree',buildings=(facade,),actors=(npc,hidden),
            remembered_buildings=(replace(facade,visible_cells=frozenset({(1,-2,0)})),),
            discovered_cells={(1,-2,0)})
        ids=[c.visual_id for c in frame.scenery]
        self.assertNotIn('actor:hidden',ids)
        self.assertNotIn('memory:building:house',ids)
        self.assertNotIn('building-door:door',ids)
        actor=frame.scenery[ids.index('actor:seen')]
        self.assertGreater(ids.index('actor:seen'),ids.index('building:house'))
        self.assertGreater(ids.index('actor:seen'),next(i for i,v in enumerate(ids) if v.endswith(':crown')))
        self.assertEqual(actor.clip_rects,(actor.bounds,))
        self.assertEqual(len(frame.ground),1)

    def test_only_visible_residents_part_a_crown_at_their_feet(self):
        npc = PreparedActor('walker','core:npc',WorldFoot(.5,-.6),True)
        cells = {(0,0,0),(0,-1,0)}
        for admitted in (True,False):
            frame = self.frame('core:oak_tree', visible_cells=cells,
                terrain_by={p:'core:grass' for p in cells},
                actors=(replace(npc,authorized_visible=admitted),))
            crown, = (c for c in frame.scenery if c.visual_id.endswith(':crown'))
            self.assertEqual(crown.fade_radius > 0,admitted)

    def test_joined_fence_turns_only_toward_observed_neighbors(self):
        def post(x,y):
            return PreparedObject(f'{x}:{y}','settlement_piece','core:animal_pen_fence_piece',
                WorldFoot(x+.5,y+.999),category='agriculture',tags=('fence',))
        rows=post(0,0),post(0,1),post(1,0)
        live=join_rails(rows,{(0,0,0),(0,1,0)})
        self.assertEqual(live[0].variant,8)
        corner=join_rails(rows,{(0,0,0),(0,1,0)},{(1,0,0)})[0]
        self.assertEqual(corner.variant,10)
        self.assertNotEqual(object_source(self.materials,live[0])[2],object_source(self.materials,corner)[2])
        self.assertEqual(rows[0].variant,0)

    def test_lights_workstations_and_furniture_have_distinct_bounded_cached_art(self):
        artwork=set()
        for kind in ('lamp_stand','brazier','campfire','butcher_table','masonry_bench',
                     'pottery_wheel','herbalist_table','tanning_rack','smoke_rack',
                     'oak_armchair','single_bed','linen_cot_bed','hooded_forge','chair',
                     'anvil','spinning_wheel','bellows','hearth_wood','bread_rack'):
            uid=f'core:{kind}_piece'
            source=fixture_source(self.materials,self.visuals,uid)
            self.assertIs(source,fixture_source(self.materials,self.visuals,uid))
            self.assertLessEqual(max(source[3:]),148)
            self.assertTrue(any(source[2][3::4]))
            self.assertNotIn(source[2],artwork,uid)
            artwork.add(source[2])

    def test_all_registered_furniture_workshops_and_clutter_resolve_beyond_unknown(self):
        from worldseed.config import DATA_DIR
        from worldseed.content.registry import ContentRegistry
        registry=ContentRegistry.load(DATA_DIR)
        for row in registry.settlement_pieces.values():
            if row.category not in ('workshop','furniture') and 'clutter' not in row.tags:
                continue
            source = fixture_source(self.materials,self.visuals,row.id)
            if source is None:
                self.assertTrue(self.visuals.ref('settlement_pieces',row.id).paths,row.id)
            else:
                self.assertTrue(any(source[2][3::4]), row.id)
