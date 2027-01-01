"""Night lighting must use admitted occupancy and moving, independent sources."""
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase

from worldseed.presentation.live_gpu_scene import LiveFire, exterior_lights, resident_home
from worldseed.presentation.gl_atmosphere import GLAtmospherePass, WorldLight, AtmosphereFrame
from worldseed.presentation.gl_worldspace import SpriteCommand, TextureBank
from worldseed.presentation.local_light import flame_position, shadow_quad
from worldseed.presentation.worldspace import WorldFoot, WorldCamera


class NightWatchTests(TestCase):
    def test_residence_requires_a_living_resident_on_that_floor_after_dark(self):
        actor = NS(home_id='cottage', alive=True, hp=24)
        occupants = {'interior:cottage:floor:1': [('ada', NS(action='sleep'))]}
        sim = NS(state=NS(npcs={'ada':actor}), clock=NS(minute=1080),
                 interiors=NS(actors_in_space=lambda space:occupants.get(space,())))
        plan = NS(floor_count=2)
        self.assertTrue(resident_home(sim,'cottage',plan))
        self.assertFalse(resident_home(sim,'cottage',None))
        actor.home_id = 'elsewhere'
        self.assertFalse(resident_home(sim,'cottage',plan))
        actor.home_id = 'cottage'
        actor.alive = False
        self.assertFalse(resident_home(sim,'cottage',plan))
        actor.alive = True
        sim.clock.minute = 360
        self.assertFalse(resident_home(sim,'cottage',plan))
        sim.clock.minute = 359
        self.assertTrue(resident_home(sim,'cottage',plan))
        occupants.clear()
        self.assertFalse(resident_home(sim,'cottage',plan))

    def test_nearby_pool_budget_preserves_distant_flame_sprites(self):
        fires = [LiveFire((i,0,0),70) for i in range(-9,1)]
        lights = exterior_lights(None,fires,(),(),(),set(),WorldFoot(.5,.5,0))
        self.assertEqual(len(lights),len(fires))
        self.assertIn((0,0,0),{f.cell for f in lights[:8]})
        self.assertEqual({f.cell for f in lights},{f.cell for f in fires})

    def test_glass_mask_follows_art_and_omits_unobserved_cells(self):
        try:
            import pygame
        except ImportError:
            self.skipTest('pygame unavailable')
        from worldseed.presentation.gpu_buildings import PreparedBuildingShell
        from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
        from worldseed.systems.building_shells import BuildingShell
        materials = GpuMaterialSource(pygame)
        cells = tuple((x,y) for x in range(5) for y in range(5))
        shell = BuildingShell('home','','residence','core:residence',cells,
                              (2,4),'door',0,'rectangular',(0,0,4,4))
        camera = WorldCamera(WorldFoot(2.5,2.5,0),480,480,48)
        visible = frozenset((x,y,0) for x,y in cells)
        for job in ('residence','inn','barracks'):
            for variant in ('','pine_march|','reed_coast|','dune_court|'):
                row = PreparedBuildingShell(replace(shell,function=job),visible,variant)
                self.check_panes(row,materials,camera)

    def check_panes(self,row,materials,camera):
        from worldseed.presentation.gpu_buildings import building_commands
        variant = row.variant_id
        dark = building_commands((row,),camera,materials)[0]
        self.assertIsNone(dark.panes)
        lit = replace(row,windows_lit=True)
        command = building_commands((lit,),camera,materials)[0]
        self.assertIs(dark.rgba,command.rgba)
        self.assertGreater(max(command.panes.rgba[3::4]),130,variant)
        partial = replace(lit,visible_cells=frozenset({(0,0,0)}))
        mask = building_commands((partial,),camera,materials)[0].panes
        self.assertFalse(any(mask.rgba[mask.image_w*48*4+3::4]))

    def test_wick_tracks_hand_and_projection_turns_away(self):
        light = WorldLight(40,40,12,1,torch_id='actor:guard')
        box = (28.,16.,52.,40.)
        guard = SpriteCommand(light.torch_id,'pose',1,bytes([255])*4,1,1,
                              box,(box,),light_foot=0.)
        actors = {light.torch_id:guard}
        self.assertIsNone(flame_position(light,{}, {},0.,0))
        def flame(pin):
            return flame_position(light, actors, {'pose':(pin,.25)},0.,0)
        self.assertGreater(shadow_quad(light,flame(.1),guard)[2][0],0)
        self.assertLess(shadow_quad(light,flame(.9),guard)[2][0],0)
        for lamp in (False,True):
            source = replace(light,torch_id='',lantern=lamp)
            self.assertNotEqual(flame_position(source,{}, {},0.,0)[2:],
                                flame_position(source,{}, {},.27,0)[2:])

    def test_real_gpu_shadow_suppresses_only_one_source_and_glass_clears(self):
        try:
            import moderngl
            ctx = moderngl.create_standalone_context(require=330,backend='egl')
        except Exception as exc:
            self.skipTest('offscreen GL unavailable '+str(exc))
        from tests.test_gpu_visibility_shader import _OffscreenWindowContext
        self.addCleanup(ctx.release)
        screen = ctx.simple_framebuffer((128,128))
        self.addCleanup(screen.release)
        post = GLAtmospherePass(_OffscreenWindowContext(ctx,screen),128,128)
        self.addCleanup(post.close)
        bank = TextureBank(ctx)
        self.addCleanup(bank.close)
        post.scene_target.clear(.28,.32,.29,1.)
        box = (54.,20.,74.,64.)
        body = SpriteCommand('actor:viewer','pose',1,bytes([255])*4,1,1,
                             box,(box,),light_foot=0.)
        left = WorldLight(43.,57.,16.,.8,spill=(1<<25)-1)
        right = replace(left,x=99.)
        def red(lights,rows,x=80,y=64):
            fx = AtmosphereFrame(1260,lights=lights,outdoors=True)
            post.present(fx,local_scene=(rows,bank,{}))
            return screen.read(viewport=(x,127-y,1,1),components=3,alignment=1)[0]
        shade = red((left,),(body,))
        self.assertGreater(red((left,),())-shade,15)
        self.assertGreater(red((left,right),(body,))-shade,15)
        house = replace(body,visual_id='building:a',panes=body,light_foot=None)
        lit = red((),(house,),62,48)
        occluded = red((),(house,body),62,48)
        self.assertGreater(lit-occluded,100)
        self.assertEqual(occluded,red((),(),62,48))
        self.assertEqual(shade,red((left,),(body,)))
        # Door at (64,40). Test the pool beyond a walker, not the door leaf.
        door = replace(body,visual_id='building-door:gate',texture_id='gpu:building-door:oak:8',
                       outlets=((10.,20.,32.,(1<<25)-1),),light_foot=None)
        baseline = red((),(),64,80)
        open_light = red((),(door,),64,80)
        self.assertGreater(open_light,baseline+30)
        self.assertLess(red((),(door,body),64,80),open_light-25)
        self.assertEqual(red((),(replace(door,texture_id='gpu:building-door:oak:0'),),64,80),baseline)
        self.assertEqual(red((),(replace(door,remembered=True),),64,80),baseline)
        for i,(dx,dy) in enumerate(((0,1),(-1,0),(0,-1),(1,0))):
            gate = replace(door,outlets=((10.,44.,32.,(1<<25)-1|(i<<25)),))
            self.assertGreater(red((),(gate,),64+dx*36,64+dy*36),baseline+30)
            self.assertEqual(red((),(gate,),64-dx*48,64-dy*48),baseline)
