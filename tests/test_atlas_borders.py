"""The chart must never promote a travel hex to a discovery or a claim."""
from copy import deepcopy
import os
from types import SimpleNamespace as Box
import unittest
from unittest.mock import patch

from worldseed.config import CHUNK_SIZE
from worldseed.core.coords import ChunkKey
from worldseed.ui import atlas_borders as borders
from worldseed.ui.atlas_map import atlas_input, begin_atlas
from worldseed.ui.atlas_panel import _position
from worldseed.ui.atlas_symbols import OUTLINE
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.world.atlas import AtlasMarker, AtlasSnapshot
from worldseed.world.atlas_frontier import Influence, political_survey
from worldseed.world.hex_grid import at


def chart():
    view = AtlasSnapshot(-8,0,16,height=8)
    for cx in (-1,0):
        view.chunks[ChunkKey(cx,0,0)] = ['grass'] * CHUNK_SIZE**2
    view.chunks[ChunkKey(0,0,0)][2*CHUNK_SIZE+1] = None
    view.chunks[ChunkKey(-1,0,0)][4*CHUNK_SIZE-1] = 'lake'
    view.influence = {(-1,0): Influence('west','Market League',58,True),
                      (0,0): Influence('','Wilderness',0,False)}
    return view


class Claims(unittest.TestCase):
    def test_no_invention_of_wilderness_or_disclosure_of_a_secret_faction(self):
        view = chart()
        sim = Box(state=Box(territory_control={
            '-1,0': Box(controller_faction_id='hidden',control_strength=84,contested=True),
            '0,0': Box(controller_faction_id='',control_strength=0,contested=False)},
            factions={'hidden': Box(name='Hidden Crown')},discovered_factions=[]))
        before = deepcopy(sim)
        self.assertEqual(political_survey(sim,view),{(0,0):view.influence[0,0]})
        self.assertEqual(sim,before)
        del sim.state.territory_control['0,0']
        self.assertEqual(political_survey(sim,view),{})
        sim.state.learned_regions = {'0,0': {'faction_id':''}}
        self.assertEqual(political_survey(sim,view),{(0,0):view.influence[0,0]})

    def test_one_front_per_change_of_control_even_across_a_negative_seam(self):
        view = chart()
        self.assertEqual(list(borders._fronts(view.influence)),[(0,0,1,0)])
        view.influence[0,0] = Influence('west','Market League',76,True)
        self.assertFalse(list(borders._fronts(view.influence)))
        view.influence[0,-1] = Influence('west','Market League',100,False)
        self.assertEqual(list(borders._fronts(view.influence)),[(0,0,0,1)])


@unittest.skipUnless(PygameTerminal.available(),'pygame optional')
class ClaimInk(unittest.TestCase):
    def test_split_hex_matches_inspection_and_includes_neither_fog_nor_water(self):
        import pygame as pg
        view = chart()
        registry = Box(terrains={'grass':Box(tags=set()), 'lake':Box(tags={'water'})})
        self.assertEqual(at(-1,0),at(0,0))
        for x in (-1,0):
            self.assertEqual(borders.land_at(view,registry,x,0),view.influence[x,0])
        for x,y in ((-1,3),(1,2)):
            self.assertIsNone(borders.land_at(view,registry,x,y))
        before = deepcopy(view)
        original = (20,30,40)
        for scale in (1,4,12):
            surface = pg.Surface((view.span*scale,view.height*scale))
            surface.fill(original)
            key = borders.draw(pg,surface,view,registry)
            self.assertCountEqual(key,view.influence.values())
            self.assertEqual(surface.get_at((8*scale,scale))[:3],OUTLINE)
            for x,y in ((-1,3),(1,2)):
                for i in range(scale):
                    for j in range(scale):
                        self.assertEqual(surface.get_at(((x+8)*scale+i,y*scale+j))[:3],original)
        self.assertEqual(view,before)

    def test_water_only_claim_does_not_enter_the_key(self):
        import pygame as pg
        view = chart()
        view.chunks[ChunkKey(0,0,0)] = ['lake'] * CHUNK_SIZE**2
        registry = Box(terrains={'grass':Box(tags=set()), 'lake':Box(tags={'water'})})
        screen = pg.Surface((160,80))
        self.assertEqual(borders.draw(pg,screen,view,registry),(view.influence[-1,0],))

    def test_toggles_hover_and_legacy_token_reuse_the_read_only_survey(self):
        from tests.test_dev22_atlas import fixture
        from worldseed.ui import guild_art
        from worldseed.ui.atlas_symbols import ChartUI

        self.enterContext(patch.dict(os.environ,SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy'))
        td,db,world,sim = fixture()
        self.addCleanup(td.cleanup)
        self.addCleanup(db.close)
        db.store_generated_chunk(ChunkKey(0,0,0),world.generator.version,
                                 ['core:grass']*CHUNK_SIZE**2)
        term = PygameTerminal(800,540)
        term.enter()
        self.addCleanup(term.restore)
        before,changes = sim.state.to_dict(),db.connection.total_changes
        begin_atlas(term,sim)
        term.present_region_map(sim)
        state = term._atlas_controls
        view,survey = state.snapshot,state.survey
        view.influence[0,0] = Influence('east','Amber Coast',74,False)
        view.markers = (AtlasMarker('town','city','North Watch',7,view.top+2),)
        term._last_mouse = _position(view,term._atlas_rect,0,0)
        with (patch('worldseed.ui.atlas_panel.read_atlas',side_effect=AssertionError),
              patch('worldseed.ui.atlas_panel.read_survey',side_effect=AssertionError),
              patch.object(guild_art,'icon',wraps=guild_art.icon) as icons,
              patch.object(ChartUI,'label',autospec=True,side_effect=ChartUI.label) as labels):
            for token in ('ATLAS:claims','ATLAS:hover','ATLAS_INSPECT','ATLAS:weather'):
                self.assertTrue(atlas_input(term,sim,token))
                term.present_region_map(sim)
            self.assertTrue(state.influence and state.weather)
            self.assertEqual((state.focus(),state.claims_in_view),((0,0),(view.influence[0,0],)))
            self.assertTrue(any('Amber Coast' in str(call.args[1]) for call in labels.call_args_list))
            targets = [r for r,t in term._pointer_targets if t=='ATLAS_POI:town']
            self.assertTrue(targets)
            self.assertTrue(all(r.top >= term._atlas_rect.top+67 for r in targets))
            self.assertTrue(atlas_input(term,sim,'ATLAS:influence'))
            self.assertFalse(state.influence)
            term.present_region_map(sim)
            self.assertTrue({'clear','cloudy','rain','storm','fog','snow'} <=
                            {call.args[1] for call in icons.call_args_list})
        self.assertIs(state.survey,survey)
        self.assertEqual(before,sim.state.to_dict())
        self.assertEqual(changes,db.connection.total_changes)
