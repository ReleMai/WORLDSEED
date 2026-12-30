"""World map interactions use only discovered terrain and detached weather."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_dev22_atlas import fixture
from worldseed.config import CHUNK_SIZE
from worldseed.core.clock import GameClock
from worldseed.core.coords import ChunkKey
from worldseed.ui.atlas_map import atlas_input, begin_atlas, end_atlas, pointer_cell
from worldseed.ui.atlas_relief import UNKNOWN, render_landscape
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.world.atlas import read_atlas
from worldseed.world.atlas_survey import read_survey
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.landforms import SEA_LEVEL_REFERENCE


class SurveyTests(unittest.TestCase):
    def setUp(self):
        td,self.db,self.world,self.sim = fixture()
        self.addCleanup(td.cleanup)
        self.addCleanup(self.db.close)
        self.sim.clock = GameClock()
        self.sim.seed = b'map'
        self.sim.discovered_tiles_set = {f'{x},{y},0' for x in range(-14,15) for y in range(-12,12)
                                         if not (x==4 and y==4)}
        for cy in (-1,0):
            for cx in (-1,0):
                self.db.store_generated_chunk(ChunkKey(cx,cy,0), self.world.generator.version,
                                              ['core:grass'] * (CHUNK_SIZE**2))
        self.weather_calls = []
        self.sim.environment = SimpleNamespace(weather=SimpleNamespace(at=self.weather))
        self.domain_calls = []
        self.world.generator.hydrology = SimpleNamespace(
            domain_for_world=HydrologyGenerator.domain_for_world,
            cached_domain=self.domain,version=1,morphology_version=1)

    def domain(self, x, y):
        self.domain_calls.append((x,y))
        return SimpleNamespace(elevation_at=lambda i,j:SEA_LEVEL_REFERENCE+20*i+15*j)

    def weather(self,minute,x,y):
        self.assertEqual(minute,self.sim.clock.minute)
        self.assertIn(f'{x},{y},0',self.sim.discovered_tiles_set)
        self.weather_calls.append((x,y))
        return dict(kind='snow',rain=4,snow=4,wind_speed=65,wind_dx=-300,
                    wind_dy=100,fog=31,wetness=54,temp_c=-4)

    def test_strict_bounds_no_weather_or_height_over_unseen_or_missing_cells(self):
        view = read_atlas(self.sim,(0,0),32,height=14)
        self.assertIsNone(view.terrain_at(3,7))
        self.assertEqual(view.terrain_at(-1,-7),'core:grass')
        survey = read_survey(self.sim,view)
        self.assertEqual(survey.relief_at(-1,-7), -125)
        self.assertEqual(survey.weather_at(0,0)['snow'],4)
        self.assertIn((0,0),self.weather_calls)
        self.assertLessEqual(len(self.weather_calls),81)
        self.assertEqual(len(self.domain_calls),4)
        self.assertIsNone(survey.weather_at(4,4))
        self.assertIsNone(survey.relief_at(4,4))
        self.sim.discovered_tiles_set.add('600,20,0')
        self.weather_calls.clear()
        self.domain_calls.clear()
        empty = read_survey(self.sim,read_atlas(self.sim,(600,20),64))
        self.assertFalse(empty.observations)
        self.assertFalse(self.weather_calls or self.domain_calls)

    def test_no_prepared_relief_is_explicit_and_legacy_weather_is_optional(self):
        self.world.generator.hydrology = None
        self.sim.environment = None
        view = read_atlas(self.sim,(0,0),32)
        survey = read_survey(self.sim,view)
        self.assertIsNone(survey.relief_at(0,0))
        self.assertIsNone(survey.weather_at(0,0))
        self.assertEqual(view.terrain_at(0,0),'core:grass')


@unittest.skipUnless(PygameTerminal.available(), 'pygame optional')
class MapControlsTests(unittest.TestCase):
    domain = SurveyTests.domain
    weather = SurveyTests.weather

    def setUp(self):
        SurveyTests.setUp(self)
        self.term = PygameTerminal()
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.pg = self.term.pg
        begin_atlas(self.term,self.sim)
        self.state = self.term._atlas_controls
        self.term.present_region_map(self.sim)

    def send(self,token):
        self.assertTrue(atlas_input(self.term,self.sim,token),token)
        self.term.present_region_map(self.sim)

    def event(self,kind,**kwargs):
        pg = self.pg
        pg.event.clear()
        pg.event.post(pg.event.Event(kind,**kwargs))
        return self.term.read_key()

    def test_hover_layers_and_pins_read_only_from_one_snapshot(self):
        original = self.sim.state.to_dict()
        changes = self.db.connection.total_changes
        minute = self.sim.clock.minute
        calls = (list(self.domain_calls),list(self.weather_calls))
        self.term._last_mouse = self.term._atlas_rect.center
        def pixels():
            return self.pg.image.tobytes(self.state.raster,'RGB')
        initial = pixels()
        with (patch.object(self.world.generator,'generate_chunk',side_effect=AssertionError),
              patch.object(self.world.generator,'sample_fields',side_effect=AssertionError),
              patch.object(self.world.cache,'get',side_effect=AssertionError),
              patch.object(self.db,'load_chunk_deltas',side_effect=AssertionError)):
            motion = self.event(self.pg.MOUSEMOTION,pos=self.term._atlas_rect.center,
                                rel=(1,0),buttons=(0,0,0))
            self.assertEqual(motion,'ATLAS:hover')
            self.send(motion)
            self.send('ATLAS:topo')
            topo = pixels()
            self.assertNotEqual(initial,topo)
            self.send('ATLAS:weather')
            self.assertNotEqual(topo,pixels())
            self.send('ATLAS:places')
            self.send('ATLAS_INSPECT')
            point = pointer_cell(self.term)
            self.send(self.event(self.pg.MOUSEBUTTONDOWN,button=3,pos=self.term._last_mouse))
            self.assertEqual(self.state.pin,point)
            # Lighting and weather interpolation cannot paint over the hole.
            image,_ = render_landscape(self.term._atlas_art,self.state.survey,
                                       self.world.registry,(320,240),'topo',True)
            x = int((4.5-self.state.snapshot.left)*320/self.state.span)
            y = int((4.5-self.state.snapshot.top)*240/self.state.snapshot.height)
            self.assertEqual(image.get_at((x,y))[:3],UNKNOWN)
            self.assertEqual(calls,(self.domain_calls,self.weather_calls))
        self.assertEqual(self.db.connection.total_changes,changes)
        self.assertEqual(self.sim.clock.minute,minute)
        self.assertEqual(self.sim.state.to_dict(),original)
        end_atlas(self.term)
        self.assertIsNone(self.state.raster)
        self.assertIsNone(self.state.survey)
        begin_atlas(self.term,self.sim)
        self.assertEqual(self.term._atlas_controls.pin,point)
        self.send('ATLAS:clear_pin')
        self.assertIsNone(self.term._atlas_controls.pin)

    def test_unavailable_ground_decoder_keeps_tint_and_skips_repeated_loads(self):
        from worldseed.ui.atlas_relief import SURFACE_DETAIL, _land_detail
        art = SimpleNamespace(pg=self.pg, textures={})
        tile = next(iter(SURFACE_DETAIL))
        base = self.pg.Surface((32,16))
        base.fill((143,112,64))
        cells = {(i,0):(tile,i,0) for i in (0,1)}
        view = SimpleNamespace(left=0,top=0)
        with patch.object(self.pg.image, 'load', side_effect=self.pg.error('No JPEG support')) as load:
            for _ in range(2):
                _land_detail(art,base,cells,view,set(),16,16)
            load.assert_called_once()
        self.assertEqual(base.get_at((8,8))[:3],(143,112,64))

    def test_distant_zoom_never_fills_an_unseen_neighbor(self):
        view = read_atlas(self.sim,(0,0),768,height=80)
        survey = read_survey(self.sim,view)
        image,_ = render_landscape(self.term._atlas_art,survey,
                                   self.world.registry,(768,80),'topo',True)
        x, y = 4-view.left, 4-view.top
        self.assertEqual(image.get_at((x,y))[:3],UNKNOWN)
        self.assertNotEqual(image.get_at((x+1,y))[:3],UNKNOWN)

    def test_influence_is_a_toggle_on_the_existing_exact_survey(self):
        from worldseed.world.atlas_frontier import Influence
        survey = self.state.survey
        view = self.state.snapshot
        view.influence[0,0] = Influence('league','Market League',74,False)
        before = self.sim.state.to_dict()
        def sample(x,y):
            w,h = self.state.raster.get_size()
            p = int((x+.5-view.left)*w/view.span), int((y+.5-view.top)*h/view.height)
            return self.state.raster.get_at(p)
        hole,known = sample(4,4),sample(5,4)
        self.send('ATLAS:influence')
        self.assertIs(self.state.survey,survey)
        self.assertEqual(hole,sample(4,4))
        self.assertNotEqual(known,sample(5,4))
        self.send('ATLAS:influence')
        self.assertEqual(known,sample(5,4))
        self.assertEqual(self.sim.state.to_dict(),before)

    def test_cursor_zoom_and_panning_dont_resample_until_release(self):
        term,state=self.term,self.state
        rect = term._atlas_rect
        term._last_mouse = (rect.centerx-109,rect.centery+34)
        cell = pointer_cell(term)
        previous_span = state.span
        self.send(self.event(self.pg.MOUSEWHEEL,y=1,x=0))
        self.assertLess(state.span,previous_span)
        self.assertEqual(pointer_cell(term),cell)
        count = len(self.weather_calls)
        cx,cy = state.center
        self.send('ATLAS:drag_start')
        for dx in (3,15,5,25,20):
            self.send(f'ATLAS:drag:{dx}:0')
        self.assertEqual(len(self.weather_calls),count)
        self.assertEqual(state.center,(cx-round(68*state.span/rect.width),cy))
        self.send('ATLAS:drag_end')
        self.assertGreater(len(self.weather_calls),count)
        self.send('HOME')
        self.assertEqual(state.center,(0,0))
        self.send('RIGHT')
        self.send('RIGHT')
        self.send('RIGHT')
        term._last_mouse = term._atlas_rect.center
        self.send('ATLAS:pin_here')
        self.assertIsNone(state.pin)
        self.assertIn('known',state.detail_notice)

    def test_landmark_pages_remain_reachable_and_fit_on_resize(self):
        self.sim.known_settlements = lambda: [SimpleNamespace(uid=str(i),name='Hill '+str(i),
            population=100,x=1,y=2) for i in range(45)]
        self.state.invalidate()
        for size in ((640,480),(800,520),(1280,800),(1920,1080)):
            self.term._resize(*size)
            self.term.present_region_map(self.sim)
            self.send('ATLAS:next')
            self.assertEqual(self.state.page,1)
            for box,token in self.term._pointer_targets:
                self.assertTrue(self.term.screen.get_rect().contains(box),(box,token))
            self.send('ATLAS:prev')
            self.send('ATLAS_POI:2')
            self.assertEqual(self.state.selected_marker().name,'Hill 2')
            self.send('ATLAS:focus')
            self.assertEqual(self.state.center,(1,2))
            self.send('HOME')
