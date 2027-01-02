from array import array
from types import SimpleNamespace
from unittest import TestCase

from worldseed.core import daylight
from worldseed.presentation.gpu_sun_shadows import _facade, _sun
from worldseed.systems import beast_alarm


class DaylightTests(TestCase):
    def test_batch_ray_endpoints_reverse_and_shorten_with_the_sun(self):
        blockers = array('i', [0,1024,450, 1024,3072,420, 0,8192,350])
        for minute in range(0, 1440, 13):
            for clouds in (0., .37, 1.):
                sun = _sun(minute, clouds)
                self.assertEqual(daylight.rays(sun, blockers),daylight.reference(sun, blockers))
        def ray(minute,cloud=0.):
            return daylight.rays(_sun(minute,cloud),blockers)
        east, noon, west = ray(480), ray(720), ray(960)
        self.assertGreater(east[2],0)
        self.assertLess(west[2],0)
        self.assertLess(noon[3],east[3])
        self.assertLess(ray(480,1.)[4],east[4])
        self.assertEqual(ray(0)[4],0)
        self.assertEqual(east[2:4],east[6:8])
        self.assertEqual(daylight.rays(_sun(720,0.),array('i')),array('i'))

    def test_only_currently_seen_facade_texels_can_block_rays(self):
        shell=SimpleNamespace(bounds=(3,4,4,4),footprint=((3,4),(4,4)))
        row=SimpleNamespace(shell=shell,visible_cells=frozenset({(4,4,0)}))
        source=('roof',1,bytes([255])*16,4,1)
        visible=_facade(None,row,source)
        self.assertEqual(visible[2],bytes(8)+bytes([255])*8)
        self.assertEqual(source[2],bytes([255])*16)

    def test_dry_dawn_damp_dawn_and_cool_night(self):
        from dataclasses import replace
        from worldseed.presentation.gl_atmosphere import AtmosphereFrame
        dawn = AtmosphereFrame(405, outdoors=True, sun=.80)
        self.assertEqual(dawn.ground_mist(),0)
        self.assertGreater(replace(dawn,humidity=.95).ground_mist(),.25)
        self.assertEqual(replace(dawn,humidity=.95,wind_x=2.).ground_mist(),0)
        self.assertEqual(replace(dawn,wetness=.9,rain=.8).ground_mist(),0)
        self.assertEqual(replace(dawn,minute=720,fog=.8).ground_mist(),0)
        self.assertEqual(replace(dawn,outdoors=False,fog=.8).ground_mist(),0)
        self.assertGreater(dawn.sky_grade()[0],dawn.sky_grade()[2])
        r,g,b = replace(dawn,minute=1260,sun=.1).sky_grade()
        self.assertTrue(r < g < b < .60)

    def test_visible_lamp_obeys_clock_and_stencil(self):
        from worldseed.presentation.live_gpu_scene import exterior_lights
        from worldseed.presentation.worldspace import WorldFoot
        cell = (0,0,0)
        lamp = SimpleNamespace(kind='settlement_piece', content_id='core:street_lantern',
                               foot=WorldFoot(.5,.999,0))
        sim = SimpleNamespace(clock=SimpleNamespace(minute=1080))
        light, = exterior_lights(sim, [], [lamp], (), (), {cell})
        self.assertTrue(light.lantern)
        self.assertEqual(light.spill,0)
        self.assertEqual(exterior_lights(sim, [], [lamp], (), (), set()),())
        sim.clock.minute=360
        self.assertEqual(exterior_lights(sim, [], [lamp], (), (), {cell}),())

    def test_lamp_beyond_sight_only_lights_current_open_ground(self):
        from worldseed.presentation.live_gpu_scene import exterior_lights
        sim = SimpleNamespace(clock=SimpleNamespace(minute=1299),peripheral_lamps=((0,0,0),),
            building=SimpleNamespace(blocks_sight=lambda p:False),
            registry=SimpleNamespace(terrains={"road":SimpleNamespace(blocks_sight=False)}))
        near,far = (0,1,0),(0,2,0)
        terrain = [(near,"road"),(far,"road")]
        current = {near,far}
        light, = exterior_lights(sim,[],[],terrain,(),current)
        self.assertTrue(light.spill_only)
        self.assertEqual(light.spill,(1<<17)|(1<<22))
        self.assertEqual(current,{near,far})
        sim.building.blocks_sight=lambda p:p.y==1
        blocked, = exterior_lights(sim,[],[],terrain,(),current)
        self.assertEqual(blocked.spill,0)
        self.assertFalse(exterior_lights(sim,[],[],terrain,(),{far}))
        sim.clock.minute=720
        self.assertFalse(exterior_lights(sim,[],[],terrain,(),current))

    def test_solar_motion_is_continuous_clipped_and_does_not_predict_time(self):
        from dataclasses import replace
        from worldseed.presentation.gl_worldspace import SpriteCommand
        from worldseed.presentation.worldspace import WorldCamera, WorldFoot
        from worldseed.presentation.solar_motion import SolarMotion, REALTIME_SECONDS_PER_GAME_MINUTE
        sun = SolarMotion()
        camera = WorldCamera(WorldFoot(1.,1.,0),128,128,64)
        scene = SimpleNamespace(minute=483, interior=False, camera=camera,
                                terrain=(((0,0,0),'grass'),), current_cells={(0,0,0)})
        old = SpriteCommand('sun-shadow:building:a','a',1,bytes(4),1,1,
                            (20.,0.,80.,52.),((0.,0.,64.,64.),),cast_skew=.5)
        new = replace(old,bounds=(20.,0.,70.,42.),cast_skew=20/50)
        sun.capture(scene,(old,),(0,0),0.)
        scene.minute+=1
        sun.capture(scene,(new,),(0,0),2.)
        still = 2.+REALTIME_SECONDS_PER_GAME_MINUTE/2
        frame, = sun.frame((new,),still)
        self.assertEqual(frame.bounds,(20.,0.,75.,47.))
        self.assertEqual(frame.clip_rects,((0.,0.,64.,64.),))
        self.assertEqual(sun.frame((new,),still),(frame,))
        self.assertEqual(sun.frame((new,),5.),(new,))
        self.assertEqual(scene.minute,484)
        scene.minute+=120
        sun.capture(scene,(old,),(0,0),6.)
        self.assertFalse(sun.tracks)

    def test_defender_decisions_match_reference(self):
        rows=[(gap,hp,nerve,70) for gap in (1,4) for hp in (10,25,60,100) for nerve in (30,100)]
        self.assertEqual(list(daylight.responses(rows,beast_alarm.decisions)),beast_alarm.decisions(rows))
