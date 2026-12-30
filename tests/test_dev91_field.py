from types import SimpleNamespace as Box
import unittest
from unittest.mock import patch, Mock

from worldseed.core.coords import WorldPos
from worldseed.presentation.local_sound import LocalSound
from worldseed.systems import snowpack
from worldseed.systems.caravan_freight import Freight
from worldseed.ui.router import classify_key, HUD_BUTTONS


class FieldTests(unittest.TestCase):
    def test_chest_open_close_share_a_gate(self):
        audio = object.__new__(LocalSound)
        audio.last = {}
        audio.play = Mock()
        with patch('worldseed.presentation.local_sound.time.monotonic',return_value=5) as now:
            audio.chest(True)
            audio.play.assert_called_once_with('chest_open',.38)
            audio.last['chest_open']=5
            audio.chest(False)
            audio.chest(True)
            self.assertEqual(audio.play.call_count,1)
            now.return_value=6
            audio.chest(False)
            audio.play.assert_called_with('chest_close',.38)
            audio.last['chest_close']=6
            audio.chest(True)
            self.assertEqual(audio.play.call_count,2)

    def test_existing_world_release_keys_and_context_routes(self):
        from worldseed.app import _personal_choices, _personal_action, ACTION_ROOT
        self.assertEqual([classify_key(k).kind for k in ('\r','\n','\t')],['actions','actions','console'])
        self.assertEqual(classify_key(dict(HUD_BUTTONS)['Skills']).value,'skills')
        self.assertEqual({key for key,_ in _personal_choices()},{'self:'+key for key,_ in ACTION_ROOT})
        ctx=Box(sim=Box(state=Box()))
        with patch('worldseed.app._stack_menu',return_value=None) as select:
            self.assertEqual(_personal_action(ctx,None,'self:combat'),'')
            self.assertEqual(select.call_args.args[1].current.route_id,'action-group:combat')

    def test_pack_accumulates_thaws_and_clothing_protects(self):
        sample = Mock(return_value=dict(temp_c=-8,snow=6,kind='storm'))
        weather=Box(at=sample)
        self.assertEqual([snowpack.depth(weather,t,7,3) for t in (0,60,120,240)], [0,3,6,12])
        sim=Box(environment=Box(weather=weather),state=Box(player_equipment={}),
                clock=Box(minute=360),registry=Box(items={'core:boots':Box(insulation=6)}))
        barefoot=snowpack.effort(sim,WorldPos(7,3))
        sim.state.player_equipment={'left_foot':'core:boots'}
        self.assertGreater(barefoot,snowpack.effort(sim,WorldPos(7,3)))
        self.assertEqual(snowpack.effort(sim,WorldPos(7,3,-1)),0)
        sample.side_effect=lambda t,x,y: dict(temp_c=15,snow=0) if t>=240 else dict(temp_c=-8,snow=6)
        self.assertEqual(snowpack.depth(weather,360,7,3),0)
        sample.reset_mock()
        snowpack.depth(weather,1000000,7,3)
        self.assertLessEqual(sample.call_count,19)

    def test_storm_stops_freight_once_then_releases_same_cargo(self):
        weather=Box(at=Mock(return_value=dict(temp_c=-8,snow=7,kind='storm')))
        row=Box(leader='Lee',status='traveling',route_id='r',depart_minute=240,arrive_minute=600,
                held_minutes=0,checked_minute=240,goods={'grain':7})
        route=Box(waypoints=['-3,10'],physical_route_id='road',capacity=12)
        state=Box(caravans={'c':row},trade_routes={'r':route},route_infrastructure={})
        freight=Box(state=state,economy=Box(weather=weather))
        for _ in range(2):
            Freight.hold_closed_roads(freight,300)
        self.assertEqual((row.held_minutes,row.arrive_minute),(60,660))
        self.assertEqual(weather.at.call_args_list[0].args,(240,-1280,5376))
        weather.at.return_value=dict(temp_c=8,snow=0,kind='clear')
        Freight.hold_closed_roads(freight,360)
        self.assertEqual((row.held_minutes,row.arrive_minute,row.goods),(60,660,{'grain':7}))

    def test_strike_plates_and_directions(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest("Optional pygame dependency unavailable")
        from worldseed.presentation.animal_models import PLATES,AnimalLook,animal_surface,Pose
        from tools.paint_wildlife import STRIKES
        self.assertEqual(set(PLATES),set(STRIKES))
        self.assertEqual(len(PLATES),len(set(STRIKES.values())))
        for species in PLATES:
            for dx,dy in ((-1,0),(1,1),(0,-1),(0,1),(-1,-1),(1,-1),(1,0),(-1,1)):
                frames=set()
                for phase in (0,2,5,7,11):
                    sprite=animal_surface(pg,AnimalLook(species,0,Pose(dx,dy,'pounce',phase)))
                    self.assertEqual(sprite.get_bounding_rect().bottom,96)
                    frames.add(pg.image.tobytes(sprite,'RGBA'))
                self.assertGreaterEqual(len(frames),3,(species,dx,dy))
