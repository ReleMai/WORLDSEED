"""Local ground art and injury plates must remain read-only."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase,skipUnless

try:
    import pygame as pg
except ImportError:
    pg=None

from worldseed.presentation.ground_props import CACHE_NAMES,PROFILES,surface,variant_at
from worldseed.presentation.gpu_objects import PreparedObject,object_foot,object_geometry,object_source,resource_source
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.gpu_sun_shadows import projected_shadows
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.worldspace import WorldCamera,WorldFoot
from worldseed.systems.appearance import default_appearance
from worldseed.systems.state import LivingWorldState
from worldseed.ui.body_chart import illustration,injury_flags
from worldseed.ui.health_chart import part_records,summary


class PublicAppearance(TestCase):
    def test_identity_does_not_depend_on_observation_order(self):
        cells=[(-22+i,17) for i in range(50)]
        first={c:variant_at(*c) for c in cells}
        self.assertEqual(set(first.values()),set(range(5)))
        self.assertEqual(first,{c:variant_at(*c) for c in reversed(cells)})

    def test_treatment_record_order_and_most_urgent_summary(self):
        state=LivingWorldState()
        cut=dict(part='left_arm',type='cut',bleeding=3)
        minor=dict(part='left_arm',type='bruise')
        broken=dict(part='left_arm',type='impact',fracture=True,splinted=True)
        state.player_wounds=[cut,minor,broken]
        self.assertIs(injury_flags(state.player_wounds,False)['left_arm'],cut)
        self.assertIs(injury_flags(state.player_wounds,True)['left_arm'],broken)
        self.assertEqual(part_records(state,'left_arm',True),[broken,cut,minor])
        self.assertEqual(state.player_wounds,[cut,minor,broken])
        self.assertIn('Splinted',summary(broken,True))
        self.assertIn('Bleeding',summary(cut,False))


@skipUnless(pg,'pygame optional')
class ChartAndGround(TestCase):
    def test_cache_keeps_its_art_and_scale_after_materialization(self):
        materials=GpuMaterialSource(pg)
        for structure,key in CACHE_NAMES.items():
            foot=object_foot('structure',structure,(-12,8,0))
            self.assertEqual(foot,WorldFoot(-11.5,8.95,0))
            obj=PreparedObject('cache','structure',structure,foot)
            feature=replace(obj,kind='resource',content_id=key)
            self.assertEqual(object_geometry('structure',content_id=structure)[:2],PROFILES[key][:2])
            self.assertEqual(object_source(materials,obj),resource_source(materials,feature.instance()))
            self.assertTrue(object_source(materials,obj)[0].startswith('gpu:earth:'))

    def test_original_ground_variants_and_distinct_stump_states(self):
        for key in PROFILES:
            with self.subTest(key=key):
                variants=[]
                for n in range(5):
                    sprite=surface(pg,key,n)
                    bounds=sprite.get_bounding_rect(140)
                    self.assertGreater(bounds.w,25)
                    self.assertGreater(bounds.h,21)
                    self.assertEqual(sprite.get_at((0,0)).a,0)
                    variants.append(pg.image.tobytes(sprite,'RGBA'))
                self.assertGreaterEqual(len(set(variants)),4)
        self.assertNotEqual(pg.image.tobytes(surface(pg,'cut_stump',0),'RGBA'),
                            pg.image.tobytes(surface(pg,'core:rotten_stump_cache',0),'RGBA'))

    def test_prop_shadows_start_on_ground_and_do_not_reveal_unknown_cells(self):
        camera=WorldCamera(WorldFoot(.5,.5,0),200,200,48)
        foot=WorldFoot(.5,.99,0)
        x,y=camera.to_screen(foot)
        bounds=(x-24,y-36,x+24,y)
        cmd=SpriteCommand('log','bark',1,bytes([0,0,0,255]),1,1,bounds,(bounds,))
        obj=PreparedObject('log','structure','core:natural_hollow_log',foot).instance()
        row=SimpleNamespace(instance=obj,remembered_only=False,screen_foot=(x,y))
        def shadows():
            return projected_shadows(camera,{foot.cell},(cmd,),{'log':row},600,0.)
        shadow,=shadows()
        self.assertLess(shadow.bounds[1],y)
        self.assertGreater(shadow.bounds[1],bounds[1])
        self.assertTrue(all(camera.to_world(a,b).cell==foot.cell for a,b,_,_ in shadow.clip_rects))
        row.remembered_only=True
        self.assertFalse(shadows())
        row.remembered_only=False
        row.instance=replace(obj,content_id='core:fallen_branches')
        self.assertFalse(shadows())

    def test_plate_tracks_side_layer_customization_and_care_without_state_writes(self):
        state=LivingWorldState()
        def draw(internal=False):
            before=state.to_dict()
            art=illustration(pg,state,internal)
            self.assertEqual(before,state.to_dict())
            return pg.image.tobytes(art,'RGBA')
        skin=draw()
        skeleton=draw(True)
        self.assertNotEqual(skin,skeleton)
        state.player_wounds=[dict(part='right_leg',type='cut',severity=45,bleeding=3)]
        injury=draw()
        self.assertNotEqual(injury,skin)
        self.assertEqual(draw(True),skeleton)
        state.player_wounds[0].update(part='left_leg')
        self.assertNotEqual(draw(),injury)
        state.player_wounds[0].update(part='right_leg',bandaged=True,bleeding=0)
        self.assertNotEqual(draw(),injury)
        state.player_wounds[0].update(fracture=True)
        self.assertNotEqual(draw(True),skeleton)
        state.player_wounds=[]
        self.assertEqual(draw(),skin)
        state.player_sex='female'
        state.player_appearance=default_appearance(6)
        self.assertNotEqual(draw(),skin)
