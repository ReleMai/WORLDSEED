"""Local projection stays tied to actual plans and last-known discoveries."""
from copy import deepcopy
from types import SimpleNamespace as Box
from unittest import TestCase, skipIf

from worldseed.presentation import road_edges
from worldseed.presentation.gpu_objects import PreparedObject, object_source
from worldseed.presentation.worldspace import WorldFoot
from worldseed.world.atlas import AtlasSnapshot, field_reports, political_survey
from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey

try:
    import pygame as pg
except ImportError:
    pg = None


def lane(x,y):
    return PreparedObject(f'piece:{x},{y}', 'settlement_piece', 'core:footpath_piece',
                          WorldFoot(x+.5,y+.5,0),category='road',material='earth',tags=('footpath',))


class LaneTests(TestCase):
    def test_connection_mask_uses_admitted_paving_and_actual_threshold(self):
        rows = (lane(0,0), lane(1,0), lane(0,1), lane(1,-1), lane(-1,0))
        admitted = {r.foot.cell for r in rows[:-1]}
        door = Box(cell=(0,-1,0))
        cells = road_edges.roads_and_doors(rows, [Box(shell=Box(entrance=None),doors=[door])], admitted)
        joined = road_edges.join_roads(rows,cells)
        self.assertEqual(joined[0].variant,1+2+4+16)
        self.assertEqual(rows[0].variant,0)
        self.assertNotIn((-1,0,0),cells)
        self.assertEqual(road_edges.connectivity({(1,1,0)},(0,0,0)),0)
        cells[(1,0,0)]='core:cobble_road_piece'
        self.assertEqual(road_edges.join_roads(rows,cells)[0].variant,joined[0].variant | (2<<8))

    def test_oblique_front_joins_only_real_paving_without_admitting_side_doors(self):
        rows=(lane(0,1),lane(0,2),lane(3,1))
        shell=Box(entrance=(0,0),entrances=((0,0),(3,0)))
        front=Box(shell=shell,doors=())
        admitted={r.foot.cell for r in rows}
        cells=road_edges.roads_and_doors(rows,[front],admitted)
        joined=road_edges.join_roads(rows,cells)
        self.assertEqual(joined[0].variant,5)
        self.assertEqual(joined[2].variant,0)
        self.assertNotIn((3,0,0),cells)
        self.assertEqual(len(joined),len(rows))
        live=road_edges.roads_and_doors(rows,[front],set())
        self.assertEqual(live,{(0,0,0):None})
        self.assertEqual(road_edges.join_roads(rows,live),rows)
        remembered=road_edges.roads_and_doors(rows,[],admitted)
        self.assertEqual(road_edges.connectivity(remembered,(0,1,0)),4)
        self.assertEqual(road_edges.connectivity(live|remembered,(0,1,0)),5)

    @skipIf(pg is None,"requires graphics")
    def test_software_and_gpu_share_translucent_road_shoulders_and_linked_ends(self):
        from worldseed.presentation.visuals import VisualRegistry
        from worldseed.ui.pygame_terminal import PygameTerminal
        from dataclasses import replace
        materials = Box(pg=pg,_visuals=VisualRegistry.load_default(),_read=lambda key,read:read())
        term = PygameTerminal()
        term.pg=pg
        term._visuals=materials._visuals
        term._sprite_cache={}
        piece = Box(id='core:footpath_piece',category='road',material='earth',tags=('footpath',))
        for mask in (0,5,10,255):
            road = replace(lane(0,0),variant=mask)
            label,_,pixels,w,h = object_source(materials,road)
            self.assertIn('gpu:road',label)
            fallback = term._settlement_ground_surface(piece,64,mask)
            self.assertEqual(pg.image.tobytes(fallback,'RGBA'),pixels)
            self.assertGreater(fallback.get_at((32,32)).a,230)
            for x,y,bit in ((32,0,1),(63,32,2),(32,63,4),(0,32,8),(63,0,16)):
                alpha=fallback.get_at((x,y)).a
                if mask&bit:
                    self.assertGreater(alpha,220)
                else:
                    self.assertLess(alpha,50)
            if mask==5:
                self.assertTrue(any(5<fallback.get_at((x,33)).a<220 for x in range(0,30)))

    @skipIf(pg is None,"requires graphics")
    def test_each_planned_camp_piece_has_distinct_grounded_art(self):
        from worldseed.presentation.civic_art import CAMP, civic_surface
        images=set()
        for piece in CAMP:
            surface=civic_surface(pg,piece)
            self.assertGreater(surface.get_bounding_rect().bottom,surface.get_height()*.75,piece)
            images.add(pg.image.tobytes(surface,'RGBA'))
        self.assertEqual(len(images),12)


class SurveyTests(TestCase):
    def setUp(self):
        self.district={'name':'Crows','camp':[3,4],'warrants':{}}
        self.sim=Box(state=Box(frontier={'town':self.district},npcs={'quinn':Box(name='Quinn',x=8,y=5)},
                               factions={'league':Box(name='Market League')},discovered_factions=[],
                               territory_control={'0,0':Box(controller_faction_id='league',control_strength=65,
                                                          contested=True)}))
        self.view=AtlasSnapshot(0,0,16)
        self.chunk=[None]*(CHUNK_SIZE**2)
        self.chunk[4*CHUNK_SIZE+5]='core:grass'
        self.view.chunks[ChunkKey(0,0,0)] = self.chunk

    def test_camp_requires_disclosure_or_discovery_and_bounty_uses_reported_area(self):
        markers=lambda:list(field_reports(self.sim,self.view))
        self.assertFalse(markers())
        self.chunk[4*CHUNK_SIZE+3]='core:grass'
        self.assertEqual(markers()[0].kind,'bandit_camp')
        self.chunk[4*CHUNK_SIZE+3]=None
        self.district['camp_known']=True
        self.district['warrants']['quinn']=dict(status='open',x=7,y=15)
        before=deepcopy(self.sim)
        camp,wanted=markers()
        self.assertEqual(self.sim,before)
        self.assertEqual((camp.x,camp.y),(3,4))
        self.assertEqual((wanted.x,wanted.y),(7,15))
        self.assertEqual(self.view.search_areas,[(7,15,16)])
        self.district['warrants']['quinn']['status']='paid'
        self.assertEqual([m.name for m in markers()],['Crows'])

    def test_influence_requires_discovered_faction_and_exact_tile(self):
        self.assertFalse(political_survey(self.sim,self.view))
        self.sim.state.discovered_factions=['league']
        before=deepcopy(self.sim)
        self.view.influence=political_survey(self.sim,self.view)
        self.assertIsNone(self.view.influence_at(4,4))
        row=self.view.influence_at(5,4)
        self.assertEqual((row.label,row.strength,row.contested),('Market League',65,True))
        self.assertEqual(self.sim,before)
