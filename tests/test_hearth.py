"""Night presentation, command costs, legacy saves and bounded encounter placement."""
from array import array
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.core.coords import WorldPos
from worldseed.core.daylight import fuel_levels, fuel_reference
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.live_gpu_scene import capture_live_scene,player_foot
from worldseed.presentation.worldspace import WorldCamera
from worldseed.sim.commands import TendFireCommand
from worldseed.systems import hearth, night_visitors
from worldseed.systems.state import LivingWorldState,StructureInstance,pos_key,FireCell
from worldseed.ui.fire_controls import nearby


class HearthTests(TestCase):
    def test_native_fuel_curve_and_coal_tail(self):
        rows = array('i',(v for duration in (80,90,360)
                          for left in range(-16,366) for v in (left,duration,12)))
        self.assertEqual(fuel_levels(rows),fuel_reference(rows))
        curve = [hearth.brightness(i) for i in range(-12,361)]
        self.assertEqual((0,160,1000),(curve[0],curve[12],curve[-1]))
        self.assertTrue(all(a<b for a,b in zip(curve,curve[1:])))
        with self.assertRaises(ValueError):
            fuel_levels(array('i',[8,0,12]))

    def test_legacy_load_does_not_refill_on_second_resume(self):
        key = pos_key(1,2,0)
        raw = {'structures':{key:dict(structure_id='core:forge',x=1,y=2,z=0)},'clock_minute':999}
        state = LivingWorldState.from_dict(raw)
        self.assertEqual(1359,state.structures[key].fuel_until)
        self.assertNotIn('fuel_until',raw['structures'][key])
        state.clock_minute = 1363
        state.player_torch_until = 1400
        saved = state.to_dict()
        restored = LivingWorldState.from_dict(saved)
        self.assertEqual(1400,restored.player_torch_until)
        self.assertEqual(-4,hearth.remaining(restored.structures[key],1363))
        saved['structures'][key]['fuel_until'] = -5
        self.assertTrue(any('station fuel' in v for v in validate_sim_state(saved)))

    def test_feed_cold_station_block_invalid_actions_and_resume(self):
        sim,_ = prepared_engine(self)
        p=sim.player_pos.moved(1,0)
        inv=sim.entities.get(1,Inventory)
        key=pos_key(p.x,p.y,p.z)
        station=StructureInstance('core:campfire',p.x,p.y,0,fuel_until=sim.clock.minute)
        sim.state.structures[key]=station
        sim.visible_tiles_set.add(key)
        self.assertNotIn('core:campfire',sim.building.nearby_station_ids(sim.player_pos))
        before=inv.count('core:wood')
        sim.execute(TendFireCommand(1,'wood',p.x+7,p.y,0))
        self.assertEqual(inv.count('core:wood'),before)
        with patch.object(sim.building,'wet_station',return_value=False):
            sim.execute(nearby(sim)['fuel:'+key][1])
            self.assertEqual(hearth.remaining(station,sim.clock.minute),120)
            self.assertEqual(inv.count('core:wood'),before-1)
            self.assertIn('core:campfire',sim.building.nearby_station_ids(sim.player_pos))
            camera = WorldCamera(player_foot(sim),480,360,40)
            for elapsed,power in ((0,True),(120,True),(131,True),(132,False)):
                sim.clock.minute=sim.state.clock_minute=station.fuel_until-120+elapsed
                state=sim.state.to_dict()
                snapshot = capture_live_scene(sim,camera)
                self.assertEqual(state,sim.state.to_dict())
                self.assertEqual(snapshot.meters[0][1],120-elapsed)
                self.assertEqual(any(f.cell==(p.x,p.y,0) for f in snapshot.fires),power)
        with patch.object(sim.building,'wet_station',return_value=True):
            self.assertFalse(hearth.tend(sim,TendFireCommand(1,'wood',p.x,p.y,0))[0])

    def test_torch_and_moving_wick(self):
        sim,_ = prepared_engine(self)
        inv=sim.entities.get(1,Inventory)
        command=nearby(sim)['torch'][1]
        self.assertFalse(hearth.tend(sim,command)[0])
        inv.add('core:brush',1)
        sim.state.player_equipment['offhand']='core:iron_heater_shield'
        self.assertFalse(hearth.tend(sim,command)[0])
        sim.state.player_equipment.clear()
        sim.execute(command)
        self.assertEqual(sim.state.player_torch_until-sim.clock.minute,90)
        self.assertEqual(inv.count('core:brush'),0)
        camera=WorldCamera(player_foot(sim),360,240,36)
        snap=capture_live_scene(sim,camera)
        self.assertTrue(snap.viewer_look.watch_torch)
        from worldseed.presentation.local_light import flame_position
        light=next(f for f in snap.atmosphere().lights if f.torch_id)
        carrier={light.torch_id:NS(texture_id='frame',bounds=(0,0,60,60))}
        def spread(source):
            x=[flame_position(source,carrier,{'frame':(.5,.5)},i/30,0)[2] for i in range(60)]
            return max(x)-min(x)
        self.assertGreater(spread(replace(light,sprinting=True)),2*spread(light))
        sim.execute(nearby(sim)['torch'][1])
        self.assertFalse(capture_live_scene(sim,camera).viewer_look.watch_torch)

    def test_torch_fuel_never_changes_the_actor_or_fire_search_bounds(self):
        from worldseed.systems.state import CreatureState
        sim,_ = prepared_engine(self)
        sim.visible_tiles_set.update((pos_key(8,9,0),pos_key(9,9,0),pos_key(10,9,0)))
        sim.state.creatures['hunter'] = CreatureState('hunter','core:rime_tusk',8,9,0,40)
        sim.state.fires['flame'] = FireCell(10,9,0,60,80)
        camera = WorldCamera(player_foot(sim),360,240,36)
        for fuel in (0,90,45,1):
            with self.subTest(fuel=fuel):
                sim.state.player_torch_until = sim.clock.minute+fuel
                frame = capture_live_scene(sim,camera)
                self.assertEqual(bool(frame.viewer_look.watch_torch),bool(fuel))
                self.assertIn('creature:hunter', [actor.uid for actor in frame.actors])
                self.assertIn((10,9,0), [f.cell for f in frame.fires if not f.torch_id])

    def test_wildfire_coals_are_temporary_and_do_no_damage(self):
        sim,_=prepared_engine(self)
        key=pos_key(10,9,0)
        sim.state.fires[key]=FireCell(10,9,0,40,1)
        with patch.object(sim.environment.weather,'at',return_value={'rain':0}):
            sim.environment._spread_fire(sim.clock.minute)
        self.assertNotIn(key,sim.state.fires)
        camera=WorldCamera(player_foot(sim),480,360,40)
        sim.visible_tiles_set.add(key)
        self.assertTrue(any(f.fuel==0 for f in capture_live_scene(sim,camera).fires))
        sim.clock.minute+=12
        self.assertFalse(capture_live_scene(sim,camera).fires)

    def test_eye_marks_and_occlusion(self):
        from worldseed.presentation.actor_poses import Pose
        from worldseed.presentation.animal_models import AnimalLook,eye_marks,EYES
        for species in EYES:
            for phase in range(8):
                def pins(dx,dy,action='walk'):
                    return eye_marks(AnimalLook(species,1,Pose(dx,dy,action,phase)))
                self.assertAlmostEqual(pins(1,0)[1][0]+pins(-1,0)[1][0],1)
                self.assertIsNone(pins(0,-1))
                self.assertIsNone(pins(1,1,'dead'))
                self.assertIsNone(pins(0,1,'sleep'))
                self.assertNotEqual(pins(0,1)[1][0],pins(0,1)[1][2])

    def test_new_species_use_two_slots_and_respect_settlement_limits(self):
        sim,_=prepared_engine(self)
        nv=night_visitors
        day=next(i for i in range(1,80) if tuple(nv._hunter(sim.seed,i,j,k)
                 for j,k in enumerate(nv.KINDS))==nv.ALTERNATES)
        sim.clock.minute=sim.state.clock_minute=day*1440+1300
        physical=sim.settlement_physicalization
        # A bare square inside the plan and an outlying prepared parcel are both protected.
        plan=NS(atlas_bounds=(4,4,19,19))
        sim.settlement_physicalization=NS(active_settlement_ids=('s',),
            skeleton_for=lambda uid:NS(plan=plan),cell_at=lambda q:NS(settlement_id='s' if q.x==20 else ''))
        with patch.object(nv,'_offsets',side_effect=lambda seed,night,slot:((10,slot),(11,slot),(12,slot))), \
             patch.object(sim.resources,'blocks_movement',return_value=False):
            nv.update(sim)
            nv.update(sim)
        sim.settlement_physicalization=physical
        hunters=[c for c in sim.state.creatures.values() if c.uid.startswith('night:')]
        self.assertEqual({c.species_id for c in hunters},set(nv.ALTERNATES))
        self.assertEqual([(c.x,c.y) for c in hunters],[(21,9),(21,10)])
        self.assertTrue(all(c.threat_x is None for c in hunters))
        sim.clock.minute+=700
        nv.update(sim)
        self.assertFalse(any(k.startswith('night:') for k in sim.state.creatures))

    def test_station_animation_only_while_working(self):
        try:
            import pygame as pg
        except ImportError:
            self.skipTest('requires pygame')
        from worldseed.presentation.station_motion import animated,capture_stations
        from worldseed.presentation.gl_worldspace import SpriteCommand
        from worldseed.presentation.worldspace import WorldFoot
        from worldseed.systems.workshops import WORKSHOP_PROFILES
        materials=NS(pg=pg,_read=lambda key,load:load())
        foot=WorldFoot(3.5,4.5,0)
        box=(0.,0.,48.,48.)
        cmd=SpriteCommand('object:test','texture',1,bytes(48*48*4),48,48,box,(box,))
        prop=NS(uid='test',foot=foot,content_id='core:loom')
        view=NS(objects=(prop,),minute=500,current_cells={foot.cell})
        actor={'viewer':(WorldFoot(2.5,4.5,0),None)}
        info=capture_stations(view,actor,'viewer',None,(cmd,))[0]
        self.assertIs(animated(materials,cmd,info,1.,'core:forge'),cmd)
        self.assertFalse(capture_stations(view,actor,'viewer',None,(replace(cmd,remembered=True),)))
        for kind in WORKSHOP_PROFILES:
            with self.subTest(kind=kind):
                prop.content_id=kind
                info=capture_stations(view,actor,'viewer',None,(cmd,))[0]
                a=animated(materials,cmd,info,1.,kind)
                b=animated(materials,cmd,info,1.35,kind)
                self.assertNotEqual(a.rgba,b.rgba)
                self.assertEqual(a.bounds,b.bounds)
        job=NS(station_key=pos_key(3,4,0),status='working',complete_minute=550)
        state=NS(processing_jobs={'job':job})
        self.assertTrue(capture_stations(view,{},'viewer',state,(cmd,))[0][2])
        view.minute=550
        self.assertFalse(capture_stations(view,{},'viewer',state,(cmd,))[0][2])
