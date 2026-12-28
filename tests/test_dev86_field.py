"""Indoor sight, retained HUD previews and exact construction admission."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from tests.test_gpu_house_alignment import shell, prepared
from tests.test_homestead_safety import prepared_engine
from worldseed.presentation.construction_art import capture_sites, roof_sections, site_commands
from worldseed.presentation.floor_cutaway import focus_floor
from worldseed.presentation.gpu_buildings import building_hit_regions
from worldseed.presentation.gpu_interiors import InteriorTile, _floor_runs, _merge_spans
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.interior_visibility import visible_floor_rects, remember_floor_rects
from worldseed.systems.state import LivingWorldState
from worldseed.ui.pygame_terminal import PygameTerminal


class FieldTests(TestCase):
    def test_stance_compatibility(self):
        for name in ('sneak','crouch'):
            state=LivingWorldState.from_dict({'player_hunting_stance':name})
            self.assertTrue(state.player_stealth_mode)
            self.assertEqual(state.player_hunting_stance,'stalk')
            self.assertEqual(LivingWorldState.from_dict(state.to_dict()).player_hunting_stance,'stalk')

    def test_spans_preserve_holes_texture_boundaries_and_shade(self):
        cells={(x,y) for x in range(8) for y in range(6)}-{(3,2),(6,3)}
        rows=[(x,y,x+1,y+1) for x,y in cells]
        merged=_merge_spans(rows)
        self.assertLess(len(merged),len(cells))
        self.assertCountEqual(cells,[(x,y) for a,b,c,d in merged
                                      for x in range(a,c) for y in range(b,d)])
        tiles=[InteriorTile((i*500,0,i*500+500,500),0 if i==2 else 65000,'Hall')
               for i in range(8)]
        runs=_floor_runs(tiles)
        self.assertCountEqual([r.bounds for r in runs],[(0,0,1000,500),(1000,0,1500,500),
                                                      (1500,0,3000,500),(3000,0,4000,500)])

    def test_large_plan_visible_at_distant_wing(self):
        plan=SimpleNamespace(width=240000,height=6000,walls=(),layout_id='core:modular_home',
                             explored_cells=[],explored_detail={})
        rects=visible_floor_rects(plan,237000,5200,0,40000)
        self.assertTrue(rects)
        self.assertTrue(all(a>=224500 for a,b,c,d in rects))
        remember_floor_rects(plan,rects)
        self.assertGreater(max(plan.explored_cells),4096)
        house=replace(shell(120,3),building_form='log_cabin_02')
        cells={(0,0,0),(2,2,0),(119,1,0)}
        pages=list(roof_sections(house,cells))
        self.assertEqual(len(pages),2)
        self.assertEqual(set().union(*(visible for page,visible in pages)),cells)
        self.assertEqual(sum(bool(page.entrance) for page,visible in pages),1)
        space=SimpleNamespace(shell=house)
        camera=WorldCamera(WorldFoot(115,1,0),900,600,60)
        self.assertGreater(focus_floor(camera,space).center.x,110)
        space.shell=shell(6,5)
        self.assertEqual(focus_floor(camera,space).center,WorldFoot(3,2.5,0))

    def test_staged_segments_are_detached_and_exactly_clipped(self):
        try:
            import pygame
        except ImportError:
            self.skipTest('optional pygame image dependency')
        sim,_=prepared_engine(self)
        ok,msg=sim.homestead.place('log_cabin_02',10,10,0,[(1,0,'storage')])
        self.assertTrue(ok,msg)
        cell=(15,12,0)
        rows=capture_sites(sim,{cell})
        self.assertEqual(rows,((13,10,0,(cell,)),))
        self.assertEqual(capture_sites(sim,{(16,12,0)}),())
        site=sim.homestead.project_at(cell)
        site['stage']=2
        self.assertEqual(capture_sites(sim,{cell})[0][2],2)
        camera=WorldCamera(WorldFoot(15,12,0),600,500,50)
        command,=site_commands(rows,camera,(0,0))
        self.assertEqual(command.clip_rects,((300,250,350,300),))
        self.assertEqual(command.texture_id,'building-site-0')
        house=replace(shell(3,3),building_form='log_cabin_02')
        image=SpriteCommand('building:'+house.uid,'house',1,bytes([255]*4),1,1,
                            (0,0,90,90),((30,30,60,60),))
        region,=building_hit_regions((prepared(house),),(image,),pygame,pygame.Rect(0,0,100,100))
        self.assertEqual(region['shell'].uid,house.uid)
        self.assertEqual(region['kind'],'body')

    def test_cursor_coordinates_remain_integer_on_fractional_origin(self):
        term=SimpleNamespace(_homestead_placement={'style_id':'log_cabin_02','orientation':1},
            _hover_context={'used':SimpleNamespace(collidepoint=lambda pos:True,x=0,y=0),
                'left':0,'top':0,'grid_x':41,'grid_y':89,'tile_px':36.0})
        cell=PygameTerminal._blueprint_cursor_cell(term,(25,128))
        self.assertEqual(cell,(-2,0))
        self.assertTrue(all(type(v) is int for v in cell))
