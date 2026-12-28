"""Dev77 actor read models and animation must never expand sight or drift."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase, skipUnless

try:
    import pygame as pg
except ImportError:
    pg = None

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.actor_poses import Gait, Pose, posture
from worldseed.presentation.animal_models import PLATES, animal_look, animal_size, animal_surface, carcass_look
from worldseed.presentation.character_models import player_look, model_surface
from worldseed.presentation.gl_worldspace import SpriteCommand
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.gpu_sun_shadows import actor_contacts
from worldseed.presentation.live_gpu_scene import LiveGpuSnapshot
from worldseed.presentation.local_motion import LocalMotion
from worldseed.presentation.portraits import PortraitComposer, portrait_spec
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.presentation.worldspace_adapter import PreparedActor

DIRECTIONS = ((0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1))


def scene(look, actors=()):
    foot = WorldFoot(.5,.5)
    return LiveGpuSnapshot(WorldCamera(foot,512,320,32),foot,(),(),actors,
                           frozenset({foot.cell}),frozenset(),(),(),700,'summer',viewer_look=look)


class PoseTests(TestCase):
    def test_state_postures_and_blackout_are_observational(self):
        state=Box(player_facing_dx=-1,player_facing_dy=0,player_hunting_stance='stalk',
                  player_wounds=[{'blackout_until':313}],player_readied_weapon='core:iron_sword')
        self.assertEqual(player_look(state,minute=309).pose,Pose(-1,0,'downed'))
        self.assertEqual(player_look(state,minute=314).pose,Pose(-1,0,'stalk'))
        self.assertEqual(player_look(state,minute=314).gear,(('hand','core:iron_sword'),))
        self.assertEqual(state.player_wounds,[{'blackout_until':313}])
        self.assertEqual(posture(Box(hp=0),120).action,'dead')
        self.assertEqual(posture(Box(),120,activity='working').action,'work')
        self.assertEqual(posture(Box(),120,activity='sleeping').action,'sleep')

    def test_gait_is_bounded_and_driven_by_motion_in_current_space(self):
        gait = Gait()
        def sample(x,t,space='room'):
            gait.sample(space,[('player',WorldFoot(x,.5),Pose(),True)],t,sprint=True)
            return gait.pose('player',Pose(),t,keep_heading=True)
        self.assertEqual(sample(.5,0),Pose())
        self.assertEqual(sample(.5,.05),Pose())
        running = sample(.8,.1)
        self.assertEqual(running.action,'sprint')
        self.assertEqual((running.dx,running.dy),(1,0))
        self.assertNotEqual(sample(1.1,.16).phase,running.phase)
        self.assertEqual(sample(1.1,.4),Pose(1,0))
        self.assertEqual(sample(1.2,.46,'outside'),Pose())
        self.assertEqual(sample(5,.49,'outside'),Pose())
        gait.sample('outside',[],.5)
        self.assertEqual(gait.rows,{})

    def test_fall_requires_seen_death_and_disappears_when_sight_breaks(self):
        state=Box(legacy=[],npcs={},interior_actors={})
        motion = LocalMotion()
        look=player_look(Box())
        seen=PreparedActor('npc:one','core:npc',WorldFoot(.6,.5),True,look=look)
        initial=scene(look,(seen,))
        motion.with_fallen(None,initial,state)
        state.npcs['one']=Box(alive=False,x=0,y=0,z=0)
        state.legacy.append(Box(x=0,y=0,z=0))
        fresh=scene(look)
        display=motion.with_fallen(initial,fresh,state)
        self.assertEqual([a.look.pose.action for a in display.actors],['dead','dead'])
        self.assertEqual(fresh.actors,())
        hidden=replace(fresh,current_cells=frozenset())
        self.assertFalse(motion.with_fallen(fresh,hidden,state).actors)
        self.assertFalse(motion.with_fallen(hidden,fresh,state).actors)


@skipUnless(pg,'requires pygame')
class ActorArtTests(TestCase):
    def test_each_heading_and_gait_has_unique_planted_frames(self):
        look=player_look(Box(player_equipment={'body':'core:iron_lamellar_vest'}))
        for action in ('walk','sprint','crouch','stalk','idle','guard','downed','dead'):
            pixels=set()
            phases=range(8) if action in ('walk','sprint','crouch','stalk') else (-1,)
            for dx,dy in DIRECTIONS:
                for phase in phases:
                    image=model_surface(pg,replace(look,pose=Pose(dx,dy,action,phase)))
                    self.assertEqual(image.get_bounding_rect().bottom,image.get_height(),action)
                    pixels.add(pg.image.tobytes(image,'RGBA'))
            self.assertEqual(len(pixels),8*len(phases),action)

    def test_equipped_gear_and_gait_update_both_body_and_cast_without_translation(self):
        source=GpuMaterialSource(pg)
        base=scene(player_look(Box()))
        look=player_look(Box(player_readied_weapon='core:short_bow'))
        updated=replace(base,viewer=WorldFoot(.78,.5),viewer_look=look)
        body=SpriteCommand('actor:gpu-viewer',*source.character(look),(10,20,80,90),((30,54,60,90),))
        cast=replace(body,visual_id='sun-shadow:cast:actor:gpu-viewer',bounds=(15,85,70,88))
        motion=LocalMotion()
        motion.capture(base,(),100,None,0,materials=source)
        motion.capture(updated,(body,cast),100,None,.1,materials=source)
        frame=motion.animate((body,cast),.1)
        self.assertNotEqual(body.texture_id,frame[0].texture_id)
        self.assertEqual(frame[0].texture_id,frame[1].texture_id)
        self.assertNotEqual(body.texture_id,source.character(base.viewer_look)[0])
        for src,dst in zip((body,cast),frame):
            self.assertEqual((src.bounds,src.clip_rects),(dst.bounds,dst.clip_rects))
        self.assertEqual(motion.animate((body,cast),.3),(body,cast))

    def test_species_plates_all_resolve_at_native_aspect_and_fit_baseline(self):
        registry=ContentRegistry.load(DATA_DIR)
        self.assertEqual(set(registry.species),{'core:'+s for s in PLATES})
        pixels=set()
        for content in registry.species:
            c=Box(uid='one',species_id=content)
            look=animal_look(c)
            self.assertEqual(look,animal_look(c))
            width,height=animal_size(look)
            image=animal_surface(pg,look)
            self.assertAlmostEqual(width/height,image.get_width()/image.get_height())
            self.assertEqual(image.get_bounding_rect().bottom,image.get_height(),content)
            blank=pg.image.tobytes(image,'RGBA')
            pixels.add(blank)
            dead=animal_surface(pg,carcass_look(content))
            self.assertNotEqual(blank,pg.image.tobytes(dead,'RGBA'),content)
            walking=animal_surface(pg,replace(look,pose=Pose(look.pose.dx,0,'walk',2)))
            self.assertNotEqual(blank,pg.image.tobytes(walking,'RGBA'),content)
        self.assertEqual(len(pixels),len(PLATES))
        self.assertIsNone(animal_look(Box(uid='fox',species_id='mod:fox')))
        sizes=[animal_size(carcass_look('core:'+k))[0] for k in ('chicken','pig','cow')]
        self.assertLess(sizes[0],sizes[1])
        self.assertLess(sizes[1],sizes[2])

    def test_contacts_require_admitted_ground_and_follow_species_size(self):
        foot=WorldFoot(1.5,1.5)
        camera=WorldCamera(foot,512,320,40)
        command=Box(visual_id='actor:hen',remembered=False)
        visual=Box(instance=Box(foot=foot,width=1.),screen_foot=camera.to_screen(foot))
        look=animal_look(Box(uid='hen',species_id='core:chicken'))
        def contacts(cells):
            return list(actor_contacts(camera,[command],cells,{'actor:hen':visual},{'actor:hen':look}))
        self.assertFalse(contacts(set()))
        contact,=contacts({foot.cell})
        left,top,right,bottom=contact.bounds
        x,y=camera.to_screen(foot)
        self.assertAlmostEqual((left+right)/2,x)
        self.assertTrue(top<y<bottom)
        self.assertTrue(contact.clip_rects)

    def test_conversation_lighting_keeps_pinned_identity_and_bounded_cache(self):
        composer=PortraitComposer(2,conversation=True)
        for version in (1,2):
            spec=portrait_spec(b'village','em', 'female',32,version=version)
            identity=spec.facial_identity
            image=composer.render(spec,192)
            self.assertEqual(identity,spec.facial_identity)
            self.assertIs(image,composer.render(spec,192))
            self.assertNotEqual(pg.image.tobytes(image,'RGBA'),
                                pg.image.tobytes(PortraitComposer().render(spec,192),'RGBA'))
        self.assertEqual(composer.render_count,2)
