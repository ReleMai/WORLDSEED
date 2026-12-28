"""Room-specific camera, opening clearances and live painted hit targets."""
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase, skipUnless
from unittest.mock import patch

from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.floor_cutaway import room_cameras, FloorCamera
from worldseed.presentation.gl_worldspace import SpriteCommand, SightMask
from worldseed.presentation.gpu_interiors import InteriorObject, InteriorTile
from worldseed.presentation.interior_clip_index import InteriorClipIndex
from worldseed.presentation.interior_finishes import fit_object
from worldseed.presentation.room_entry import begin_entry, DURATION
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.ground_floor import FloorSpace
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorRect, InteriorFurniture
from worldseed.systems.interiors import InteriorSystem, position_clear
from worldseed.systems.interior_visibility import visible_floor_rects, player_sight_radius
from worldseed.ui.gpu_terminal import GpuTerminal
from worldseed.ui.interior_view import pointer_object, pointer_units
from worldseed.ui.pygame_terminal import PygameTerminal


class Movement(TestCase):
    def camp(self, x, y, transpose=False):
        # Last half of the camp's south doorway, as seen from the west.
        walls=[InteriorRect(5576,8100,180,3175),InteriorRect(5576,12775,180,3175)]
        if transpose:
            x,y=y,x
            walls=[InteriorRect(r.y,r.x,r.h,r.w) for r in walls]
        plan=InteriorPlan('interior:test','test','door',0,0,0,23800,16200,walls=walls)
        actor=InteriorActor(plan.uid,x,y)
        sim=NS(state=NS(interiors={plan.uid:plan},interior_actors={'player':actor}))
        system=InteriorSystem(sim)
        system.remember_player_sight=lambda:None
        return plan,actor,system

    def test_holding_one_key_clears_jamb_in_each_direction(self):
        for transpose in (False,True):
            for start,sign in ((5360,1),(5960,-1)):
                for near in (11285,12720):
                    plan,actor,system=self.camp(start,near,transpose)
                    for _ in range(10):
                        system.move_player(*( (0,sign) if transpose else (sign,0)),step=110)
                        self.assertTrue(position_clear(plan,actor.x,actor.y))
                    moved,side=(actor.y,actor.x) if transpose else (actor.x,actor.y)
                    self.assertGreater(sign*(moved-start),700)
                    self.assertTrue(11455<=side<=12595)

    def test_no_slide_through_solid_span_or_blocked_gap(self):
        for near in (13950,12720):
            plan,actor,system=self.camp(5360,near)
            if near==12720:
                plan.furniture.append(InteriorFurniture('cabinet','core:wardrobe_piece',4950,11550,600,980))
            self.assertTrue(position_clear(plan,actor.x,actor.y))
            for _ in range(10):
                system.move_player(1,0)
            self.assertEqual((actor.x,actor.y),(5360,near))

    def test_extended_sight_stops_at_room_partition(self):
        plan=InteriorPlan('interior:test','test','door',0,0,0,21000,5000,
                          walls=[InteriorRect(9000,0,40,5000)])
        self.assertGreater(player_sight_radius(65535),12000)
        tiles=visible_floor_rects(plan,1000,2000,0,0)
        self.assertTrue(any(c>8200 for a,b,c,d in tiles))
        self.assertTrue(all(c<=9000 for a,b,c,d in tiles))
        self.assertFalse(plan.explored_cells)


def cutaway():
    foot=WorldFoot(1778.5,324.5,0)
    street=WorldCamera(foot,1254,777,40)
    space=FloorSpace(1773,321,7/23800,5/16200,NS(bounds=(1773,321,1779,325)))
    town,detail=room_cameras(street,space)
    return (NS(camera=street,interior=False,viewer=WorldFoot(1778.5,326.,0)),
            NS(camera=town,interior=True,viewer=foot,floor_camera=FloorCamera(detail,space,foot),
               interior_scene=NS(space_id='interior:test'),viewer_look=NS(pose=Pose())))


def sprite(uid,rect):
    return SpriteCommand(uid,'id',1,b'\xff'*16,2,2,rect,(rect,))


class RoomProjection(TestCase):
    def test_moving_room_reuses_street_without_clearing_its_pixels(self):
        import sys
        try:
            import moderngl
            context=moderngl.create_standalone_context(require=330,
                **({} if sys.platform=='win32' else {'backend':'egl'}))
        except Exception as exc:
            self.skipTest('optional offscreen OpenGL unavailable: '+type(exc).__name__)
        from tests.test_gpu_visibility_shader import _OffscreenWindowContext
        from worldseed.presentation.gl_worldspace import GLWorldspaceRenderer
        self.addCleanup(context.release)
        texture=context.texture((96,64),4)
        self.addCleanup(texture.release)
        target=context.framebuffer(color_attachments=[texture])
        self.addCleanup(target.release)
        renderer=GLWorldspaceRenderer(_OffscreenWindowContext(context,target),96,64)
        self.addCleanup(renderer.close)
        street=sprite('memory:street',(0,0,96,64))
        frame=NS(commands=(street,))
        clear=(0.,0.,0.,0.)
        grade=(.8,.8,.8)
        for x in (15,60):
            wall=replace(sprite('interior-wall:0',(x,0,x+15,64)),texture_id='wall',
                         rgba=bytes((44,66,88,255))*4)
            renderer.draw((street,wall),target=target,clear=clear,memory_grade=grade)
            expected=target.read(components=4,alignment=1)
            rows,background=renderer.cutaway((street,wall),frame,target,clear,grade)
            self.assertEqual(rows,(wall,))
            renderer.draw(rows,target=target,clear=background,memory_grade=grade)
            self.assertEqual(target.read(components=4,alignment=1),expected)

    def test_town_stays_at_street_zoom_and_pointer_roundtrips(self):
        before,after=cutaway()
        self.assertEqual(before.camera.scale,after.camera.scale)
        camera=after.floor_camera
        self.assertGreater(camera.scale,40)
        self.assertGreater(camera.camera.scale,3*after.camera.scale)
        point=WorldFoot(18.4,7.43,0)
        roundtrip=camera.to_world(*camera.to_screen(point))
        self.assertAlmostEqual(roundtrip.x,point.x)
        self.assertAlmostEqual(roundtrip.y,point.y)

    def test_camera_can_pan_indoors_without_rebuilding_backdrop(self):
        before,after=cutaway()
        foot=before.viewer
        space=after.floor_camera.space
        street=replace(before.camera,width_px=640,height_px=460,center=foot)
        outside,inside=room_cameras(street,space)
        other_outside,other_inside=room_cameras(replace(street,center=WorldFoot(1774,322,0)),space)
        self.assertEqual(outside,other_outside)
        self.assertNotEqual(inside,other_inside)
        after.camera=outside
        after.floor_camera=FloorCamera(inside,space,after.viewer)
        start=begin_entry(before,after,0).frame(after,NS(x=0,y=0),0)
        corner=WorldFoot(1773,321,0)
        projected=start.rect((*inside.to_screen(corner),*inside.to_screen(foot)))
        for actual,expected in zip(projected,(*outside.to_screen(corner),*outside.to_screen(foot))):
            self.assertAlmostEqual(actual,expected)

    def test_arrival_scales_authorized_clips_and_masks_but_not_street(self):
        old,new=cutaway()
        self.assertIsNone(begin_entry(old,new,0,reduced=True))
        self.assertIsNone(begin_entry(new,new,0))
        self.assertIsNone(begin_entry(None,new,0))
        entry=begin_entry(old,new,0)
        rect=(100,110,300,200)
        exterior=sprite('building',rect)
        player=sprite('interior-actor:player',(100,100,190,190))
        mask=SightMask('mask',1,b'\xff'*4,1,1,rect)
        floor=replace(sprite('interior-floor:0',rect),sight_mask=mask,clip_rects=((102,120,200,149),))
        viewport=NS(x=18,y=57)
        previous=0
        for time in (0.,.08,.18,.27,.4,.45):
            frame=entry.frame(new,viewport,time)
            self.assertGreater(frame.scale,previous)
            previous=frame.scale
            outside,inside,actor=frame.transform((exterior,floor,player))
            self.assertIs(exterior,outside)
            self.assertEqual(inside.clip_rects,(frame.rect(floor.clip_rects[0]),))
            self.assertEqual(inside.sight_mask.bounds,inside.bounds)
            self.assertEqual(actor.clip_rects,(actor.bounds,))
            self.assertAlmostEqual(frame.inverse(inside.bounds[:2])[0],rect[0])
        self.assertIsNone(entry.frame(new,viewport,DURATION))

    def test_bookcase_keeps_height_against_back_wall(self):
        row=InteriorObject('books','furniture','core:scroll_bookcase_piece',(1,1,2.7,1.65),2.5)
        base=(50,50,135,82.5)
        walls=InteriorClipIndex(((0,28,220,43),))
        x,y,r,b=fit_object(base,('shelf',1,b'',100,110),row,50,walls)
        self.assertGreaterEqual(y,43)
        self.assertGreater(b-y,80)
        self.assertEqual(row.h,650)

    @skipUnless(PygameTerminal.available(),'requires pygame')
    def test_painted_shelf_top_accepts_right_click_and_hidden_shelf_has_no_hit(self):
        import pygame as pg
        camera=WorldCamera(WorldFoot(3,3,0),600,600,100)
        row=InteriorObject('books','furniture','core:scroll_bookcase_piece',(1,3,2.7,3.65),2.5)
        scene=NS(objects=(row,),tiles=(InteriorTile((0,0,3000,4000),50000,'Main room'),))
        visible=sprite('interior:books',(100,195,270,365))
        memory=replace(sprite('interior-memory-object:ghost',(310,195,480,365)),remembered=True)
        plan=NS(width=6000,height=6000)
        sim=NS(interiors=NS(current_plan=lambda:plan))
        term=GpuTerminal.__new__(GpuTerminal)
        term.pg=pg
        term.screen=pg.Surface((600,600),pg.SRCALPHA)
        term._snapshot=NS(interior_scene=scene)
        term._world_commands=(visible,memory)
        term._last_mouse=(183,202)
        term._set_interior_context(scene,sim,None,term.screen.get_rect(),camera)
        self.assertLess(pointer_units(term,term._last_mouse)[1],row.y)
        self.assertEqual(pointer_object(term,term._last_mouse)['uid'],'books')
        self.assertIsNone(pointer_object(term,(340,202)))
        with patch.object(PygameTerminal,'read_key',side_effect=['INTERIOR_OBJECT:furniture:books','ESC']):
            self.assertEqual(term.read_key(),'INTERIOR_OBJECT:furniture:books')
        term._last_mouse=(310,198)
        with patch.object(PygameTerminal,'read_key',side_effect=['INTERIOR_OBJECT:furniture:books','ESC']):
            self.assertEqual(term.read_key(),'ESC')
        self.assertIsNone(pointer_object(term,(310,198)))
