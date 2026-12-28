"""Public facade art is built from the observed footprint and its real doors."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase,skipUnless
from unittest.mock import patch

try:
    import pygame as pg
except ImportError:
    pg=None

from worldseed.presentation.curtain_walls import join_walls
from worldseed.presentation.gpu_buildings import (PreparedBuildingDoor, PreparedBuildingShell,
    building_commands, building_hit_regions, load_building_art)
from worldseed.presentation.gpu_objects import PreparedObject
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource,prepare_gpu_frame
from worldseed.presentation.modular_facade import paint,wings
from worldseed.presentation.portal_art import DoorSwings,FRAMES,SWING_SECONDS,door_layout,leaf
from worldseed.presentation.worldspace import WorldCamera,WorldFoot
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.exterior_memory import RememberedShell,door_is_open,shell_thresholds
from worldseed.ui.exterior_view import shell_at_pointer


def shop():
    cells=tuple((x,y) for x in range(7) for y in range(5) if (x,y)!=(2,2) and (x or y>=2))
    return BuildingShell('forge','ironmarch','smithy','core:house',cells,(3,4),'street',0,
                         'courtyard',(0,0,6,4),((3,4),(6,2)),('street','side'))


class AssemblyTests(TestCase):
    def test_only_completed_homes_appear_with_exact_rotated_portals(self):
        from worldseed.systems.homestead_blueprints import HomesteadBlueprintService,doorway,footprint
        for orientation in range(4):
            site=dict(home_id='log_cabin',uid='cabin',z=0,x=0,y=2,
                      style_id='log_cabin_01',orientation=orientation,stage=4)
            sites={'cabin':site,'frame':dict(site,uid='frame',x=10,stage=2)}
            service=HomesteadBlueprintService(SimpleNamespace(state=SimpleNamespace(homesteads=sites)))
            self.assertEqual(set(service.completed_shells),set(footprint(site)))
            shell=service.completed_shells[doorway(site)[0]]
            self.assertEqual(shell.entrance,doorway(site)[0][:2])
            self.assertEqual(shell.door_uid,'cabin:entrance')
            height=door_layout(shell,shell.entrance)[3]*3
            self.assertEqual(height>1,orientation==0)

    def test_exact_partition_without_filling_courtyard_or_relying_on_order(self):
        shell=shop()
        def expand(s):
            return sorted((x,y) for x0,y0,x1,y1 in wings(s)
                          for x in range(x0,x1) for y in range(y0,y1))
        self.assertEqual(expand(shell),sorted(shell.footprint))
        self.assertEqual(expand(shell),expand(replace(shell,footprint=shell.footprint[::-1])))

    def test_additive_public_memory_and_legacy_primary(self):
        recorded=RememberedShell(shop(),'core:smithy')
        self.assertEqual(RememberedShell.from_row(recorded.to_row()),recorded)
        legacy=RememberedShell.from_row(recorded.to_row()[:11])
        self.assertEqual(shell_thresholds(legacy.shell),(((3,4),'street'),))
        self.assertEqual(len(legacy.to_row()),11)
        broken=recorded.to_row()
        broken[-1][1][:2]=[2,2]
        with self.assertRaises(ValueError):
            RememberedShell.from_row(broken)

    def test_crossing_state_expires_without_mutating_security(self):
        sim=SimpleNamespace(interiors=SimpleNamespace(door_open_until={'street':2}),
                            clock=SimpleNamespace(minute=2),state=SimpleNamespace(door_security={}))
        self.assertTrue(door_is_open(sim,'street'))
        self.assertFalse(door_is_open(sim,'other'))
        sim.clock.minute=3
        self.assertFalse(door_is_open(sim,'street'))
        self.assertEqual(sim.state.door_security,{})

    def test_wall_joins_only_admitted_neighbors_and_keeps_gate_span(self):
        rows=tuple(PreparedObject(str(i),'settlement_piece',piece,WorldFoot(x+.5,y+.99,0),
                                  variant=2) for i,(x,y,piece) in enumerate([
                                      (0,0,'core:town_gate_stone'),(1,0,'core:town_rampart'),
                                      (1,1,'core:town_tower_stone'),(2,0,'core:town_rampart')]))
        visible={r.foot.cell for r in rows[:3]}
        joined=join_walls(rows,visible)
        self.assertEqual([r.variant>>3 for r in joined],[2,8|4,1,0])
        self.assertEqual(joined[0].variant&7,2)
        self.assertEqual(join_walls(rows,visible,{(2,0,0)})[1].variant>>3,8|4|2)


@skipUnless(pg,'optional pygame')
class ExteriorRendering(TestCase):
    def setUp(self):
        self.materials=GpuMaterialSource(pg)
        self.camera=WorldCamera(WorldFoot(3.5,2.5,0),480,350,44)
        self.side=PreparedBuildingDoor('side',(6,2,0))
        self.street=PreparedBuildingDoor('street',(3,4,0))
        self.row=PreparedBuildingShell.observed(shop(),{self.side.cell,self.street.cell},
                                                'core:smithy',(self.side,self.street))

    def draw(self,row):
        return building_commands((row,),self.camera,self.materials)

    def test_dynamic_art_without_png_read_and_no_holes_in_click_boundaries(self):
        with patch.object(pg.image,'load',side_effect=AssertionError('static image read')):
            body=load_building_art(self.materials,self.row).body
            self.assertIs(body,load_building_art(self.materials,replace(self.row,door=None)).body)
            img=paint(pg,shop(),336,240,'core:smithy')
            self.assertEqual(pg.image.tobytes(img,'RGBA'),body[2])
            self.assertEqual(img.get_at((120,120)).a,0)
            self.assertEqual(img.get_at((24,24)).a,0)
            inn=paint(pg,replace(shop(),function='inn'),336,240)
            self.assertNotEqual(body[2],pg.image.tobytes(inn,'RGBA'))

    def test_distinct_exact_door_commands_and_pointer_targets(self):
        commands=self.draw(self.row)
        self.assertEqual(len(commands),3)
        view=pg.Rect(0,0,480,350)
        hits=building_hit_regions((self.row,),commands,pg,view)
        for hit in hits[1:]:
            expected='door' if hit['target']==(3,4) else 'door@6,2'
            self.assertEqual(shell_at_pointer({'used':view,'shell_hit_regions':hits},hit['rect'].center),
                             (shop(),expected))
        hidden=PreparedBuildingShell.observed(shop(),{self.side.cell},'',(self.side,))
        self.assertEqual([c.visual_id for c in self.draw(hidden)],['building:forge','building-door:side'])
        with self.assertRaises(ValueError):
            replace(hidden,other_doors=(self.street,))

    def test_leaf_animation_only_while_observed(self):
        closed=self.draw(self.row)
        opened=self.draw(replace(self.row,door=replace(self.street,opened=True)))
        motion=DoorSwings()
        motion.observe(closed,0)
        motion.observe(opened,1)
        middle=motion.animated(opened[1],1+SWING_SECONDS/2,self.materials)
        self.assertTrue(middle.texture_id.endswith(':'+str(FRAMES//2)))
        self.assertEqual(middle.bounds,opened[1].bounds)
        self.assertNotEqual(middle.rgba,closed[1].rgba)
        self.assertIs(motion.animated(opened[2],1.1,self.materials),opened[2])
        motion.observe((replace(opened[1],remembered=True),),1.1)
        self.assertFalse(motion.tracks)
        motion.observe(closed,1.2)
        self.assertIs(motion.animated(closed[1],1.3,self.materials),closed[1])

    def test_barn_double_gate_and_cabin_art(self):
        barn=replace(shop(),function='barn')
        self.assertGreater(door_layout(barn,barn.entrance)[2]*7,1.8)
        self.assertLess(door_layout(barn,(6,2))[2]*7,1)
        self.assertEqual(len({pg.image.tobytes(leaf(pg,'barn',n),'RGBA')
                              for n in range(FRAMES+1)}),FRAMES+1)
        cabin=replace(shop(),function='residence',building_form='log_cabin_01')
        self.assertNotEqual(pg.image.tobytes(paint(pg,barn,336,240),'RGBA'),
                            pg.image.tobytes(paint(pg,cabin,336,240),'RGBA'))

    def test_wall_in_front_of_player_has_only_local_clearance(self):
        wall=PreparedObject('city','settlement_piece','core:town_rampart',WorldFoot(3.5,3.99,0),1.01,1.69)
        def render(y):
            viewer=WorldFoot(3.5,y,0)
            visible={wall.foot.cell,viewer.cell}
            frame=prepare_gpu_frame(camera=self.camera,terrain_by={},resource_by={},resource_defs={},
                    resource_style=lambda *_:None,visible_cells=visible,discovered_cells=visible,
                    viewer=viewer,materials=self.materials,objects=(wall,))
            order=[c.visual_id for c in frame.scenery]
            self.assertEqual(order.index('actor:gpu-viewer') < order.index('object:city'), y < 3.99)
            return next(c for c in frame.scenery if c.visual_id=='object:city')
        behind=render(2.99)
        front=render(4.99)
        self.assertEqual(front.bounds,behind.bounds)
        self.assertGreater(behind.fade_radius,0.)
        self.assertEqual(front.fade_radius,0.)
