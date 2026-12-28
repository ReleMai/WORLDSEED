"""Modular homes share one depot, threshold, usable interior and inventory."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_access import reload_engine
from tests.test_homestead_safety import prepared_engine
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Position
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import FurnishHomeCommand, StoreCommand
from worldseed.systems.home_design import check_rooms, materials, module_plan, room_sites
from worldseed.systems.homestead_blueprints import footprint, door_uid, doorway, progress
from worldseed.systems.interiors import position_clear, exit_reachable, move_actor
from worldseed.ui.pygame_terminal import PygameTerminal

STYLE='log_cabin_02'
WINGS=((1,0,'storage'),(0,-1,'workshop'))


def complete(test,sim,rooms=WINGS):
    ok,msg=sim.homestead.place(STYLE,10,10,0,rooms)
    test.assertTrue(ok,msg)
    site=next(iter(sim.state.homesteads.values()))
    sim.entities.get(sim.player_id,Position).value=WorldPos(*doorway(site)[1])
    inv=sim.entities.get(sim.player_id,Inventory)
    for key,need in materials(site).items():
        inv.add(key,need)
        test.assertTrue(sim.homestead.deposit(site['uid'],key,need,inv)[0])
    for _ in range(4):
        ok,msg=sim.homestead.advance(site['uid'])
        test.assertTrue(ok,msg)
    return site


class ModularHomeTests(unittest.TestCase):
    def setUp(self):
        self.sim,self.db=prepared_engine(self)
        self.inv=self.sim.entities.get(self.sim.player_id,Inventory)

    def test_observational_rotation_connected_shell_and_costs(self):
        sim=self.sim
        before=deepcopy(sim.state.to_dict())
        for turn in range(4):
            ok,msg,site=sim.homestead.preview(STYLE,10,10,turn,WINGS)
            self.assertTrue(ok,msg)
            self.assertEqual(len(set(footprint(site))),27)
            self.assertEqual(len(list(room_sites(site))),3)
            self.assertNotIn(doorway(site)[1],footprint(site))
            self.assertEqual(progress(site)['core:wood'],(0,28*3+4+3))
            plan=module_plan(site)
            self.assertTrue(position_clear(plan,plan.entry_x,plan.entry_y))
            for room in plan.rooms:
                self.assertTrue(exit_reachable(plan,room.rect.x+3000,room.rect.y+3000))
        self.assertEqual(before,sim.state.to_dict())
        for rooms in (((1,1,'storage'),),((0,1,'living'),),WINGS*2,((1,0,'free'),)):
            self.assertFalse(sim.homestead.place(STYLE,10,10,0,rooms)[0])
        self.assertEqual(before,sim.state.to_dict())
        self.assertFalse(check_rooms([(x,0,'living') for x in range(1,201)]))

    def test_shared_passage_one_inventory_station_reach_and_save(self):
        sim=self.sim
        site=complete(self,sim)
        self.assertIn('You enter',sim.interiors.enter(door_uid(site)))
        plan=sim.interiors.current_plan()
        actor=sim.interiors.player_presence()
        self.assertFalse(position_clear(plan,9000,3000))
        actor.x,actor.y=5700,9000
        self.assertTrue(move_actor(plan,actor,600,0))
        self.assertEqual(actor.x,6300)
        chest,bench=plan.furniture
        c=sim.interiors.container_for_furniture(chest.uid)
        self.assertEqual(c.items,{})
        self.assertNotIn('core:workbench',sim._player_station_ids())
        actor.x,actor.y=7500,9000
        self.assertTrue(sim.interiors.container_in_reach(c.uid))
        with patch.object(sim,'_advance_time'),patch.object(sim,'_post_action'):
            sim.execute(StoreCommand(sim.player_id,'core:stone',1,c.uid))
        self.assertEqual(c.items,{'core:stone':1})
        actor.x,actor.y=2400,3000
        self.assertIn('core:workbench',sim._player_station_ids())
        restored,_=reload_engine(self,sim,self.db)
        self.assertEqual(restored.interiors.current_plan().furniture,plan.furniture)
        self.assertEqual(restored.interiors.container_for_furniture(chest.uid).items,c.items)
        self.assertIn('core:workbench',restored._player_station_ids())

    def test_long_house_retains_high_floor_indices_and_walkable_passage(self):
        from worldseed.systems.interior_visibility import visible_floor_rects,remember_floor_rects
        from worldseed.systems.interior_state import InteriorPlan
        site=complete(self,self.sim,())
        site=dict(site,rooms=[[i,0,'living'] for i in range(1,140)])
        plan=module_plan(site)
        x,y=plan.width-1500,3000
        self.assertTrue(exit_reachable(plan,x,y))
        patches=visible_floor_rects(plan,x,y,600,60000)
        self.assertTrue(patches)
        remember_floor_rects(plan,patches)
        self.assertGreater(max(plan.explored_cells),4096)
        self.assertEqual(InteriorPlan.from_dict(plan.to_dict()).explored_cells,plan.explored_cells)

    def test_roof_and_wall_right_click_lead_to_same_extension_menu(self):
        from worldseed import app
        from worldseed.systems.state import pos_key
        sim=self.sim
        site=complete(self,sim)
        term=SimpleNamespace(_floating_feature_shell=lambda *a:None,present_homestead_depot=lambda *a:None)
        ctx=SimpleNamespace(sim=sim,entities=sim.entities,player_id=sim.player_id,registry=sim.registry)
        sim._visible_tile_set={pos_key(*c) for c in footprint(site)}
        before=deepcopy(sim.state.to_dict())
        for part in ('body','door'):
            with patch.object(app,'_select',side_effect=['manage_blueprint',None]) as menu:
                app._building_context_menu(ctx,term,site['uid'],part)
            self.assertIn('manage_blueprint',dict(menu.call_args_list[0].args[2]))
            self.assertIn('extend',dict(menu.call_args_list[1].args[2]))
        self.assertEqual(before,sim.state.to_dict())

    def test_v14_map_space_tracks_rotated_room_bounds_and_entry(self):
        from worldseed.systems.ground_floor import floor_space,entrance_point
        sim=self.sim
        sim.world.settlement_plan_version=14
        for turn in range(4):
            ok,msg,site=sim.homestead.preview(STYLE,10,10,turn,WINGS)
            self.assertTrue(ok,msg)
            site.update(uid='test:home',stage=4)
            sim.homestead._index_completed(site)
            plan=module_plan(site)
            space=floor_space(sim,plan)
            self.assertEqual(entrance_point(plan,space,door_uid(site)),(plan.entry_x,plan.entry_y))
            x,y=space.world(plan.entry_x,plan.entry_y)
            self.assertEqual((int(x),int(y)),doorway(site)[0][:2])
            for (_,part),room in zip(room_sites(site),plan.rooms):
                self.assertEqual(space.world(room.rect.x,room.rect.y),(part['x'],part['y']))
            sim.homestead.completed_shells.clear()

    def test_cancel_extension_only_returns_paid_extra_materials(self):
        sim=self.sim
        site=complete(self,sim,())
        before=deepcopy(site)
        self.inv.add('core:pine_bough',3)
        pack=dict(self.inv.items)
        self.assertTrue(sim.homestead.extend(site['uid'],WINGS)[0])
        self.assertTrue(sim.homestead.deposit(site['uid'],'core:pine_bough',3,self.inv)[0])
        raw=sim.state.to_dict()
        raw['homesteads'][site['uid']]['extension']['rooms'][0][0]=2000
        self.assertTrue(any('modular home' in m for m in validate_sim_state(raw)))
        self.assertTrue(sim.homestead.cancel(site['uid'],self.inv)[0])
        self.assertEqual(self.inv.items,pack)
        self.assertEqual(before,site)
        self.assertIsNone(sim.homestead.project_at((13,10,0)))

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame')
    def test_interior_click_previews_then_installs_working_loom(self):
        from worldseed.app import _building_menu
        sim=self.sim
        site=complete(self,sim,())
        sim.interiors.enter(door_uid(site))
        self.inv.add('core:fiber',2)
        self.inv.add('core:wood',3)
        ctx=SimpleNamespace(sim=sim,registry=sim.registry,player_id=1,entities=sim.entities)
        with patch.dict(os.environ,SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy'):
            term=PygameTerminal(800,520)
            term.enter()
            self.addCleanup(term.restore)
            from worldseed.ui.interior_view import _furniture_sprite
            from worldseed.systems.home_furnishings import catalog
            for piece in catalog(sim.registry):
                self.assertIsNotNone(_furniture_sprite(term,None,term.pg.Rect(0,0,54,44),piece_id=piece),piece)
            keys=iter(('UI_ACTION:home:group:1','UI_ACTION:home:pick:3','UI_ACTION:home:target',
                       'UI_ACTION:home:install','ESC'))
            plan=sim.interiors.current_plan()
            before=deepcopy(sim.state.to_dict())
            def choose():
                token=next(keys)
                box=next(r for r,v in term._pointer_targets if v==token)
                term._last_mouse=(box.x+3*box.w//4,box.y+box.h//4)
                self.assertTrue(all(term.screen.get_rect().contains(r) for r,_ in term._pointer_targets))
                if token!='ESC':self.assertEqual(sim.state.to_dict(),before)
                return token
            term.read_key=choose
            with patch.object(sim,'_advance_time'),patch.object(sim,'_post_action'):
                _building_menu(ctx,term)
            self.assertEqual(len(plan.furniture),1)
            self.assertEqual(self.inv.count('core:fiber'),0)
            player=sim.interiors.player_presence()
            player.x,player.y=3000,1500
            self.assertIn('core:loom',sim._player_station_ids())

    def test_furnish_guarded_placement_and_nonduplicating_wing(self):
        sim=self.sim
        site=complete(self,sim,())
        sim.interiors.enter(door_uid(site))
        plan=sim.interiors.current_plan()
        self.inv.add('core:wood',10)
        self.inv.add('core:plant_cordage',2)
        for actor,space,x,y in ((4,plan.uid,1500,1500),(1,'elsewhere',1500,1500),
                                (1,plan.uid,3000,3000),(1,plan.uid,50,50)):
            sim.execute(FurnishHomeCommand(actor,space,'core:house_chest_piece',x,y))
        self.assertFalse(plan.furniture)
        before=self.inv.count('core:wood')
        with patch.object(sim,'_advance_time'),patch.object(sim,'_post_action'):
            cmd=FurnishHomeCommand(sim.player_id,plan.uid,'core:house_chest_piece',1500,1500)
            sim.execute(cmd)
            sim.execute(cmd)
        self.assertEqual(self.inv.count('core:wood'),before-4)
        self.assertEqual(len(plan.furniture),1)
        chest=plan.furniture[0]
        box=sim.interiors.container_for_furniture(chest.uid)
        box.items['core:wood']=2
        self.assertIn('outside',sim.interiors.exit())
        ok,msg=sim.homestead.extend(site['uid'],((-1,0,'workshop'),))
        self.assertTrue(ok,msg)
        order=site['extension']
        self.assertIs(sim.homestead.project_at((7,10,0)),order)
        for key,need in materials(order).items():
            self.inv.add(key,need)
            self.assertTrue(sim.homestead.deposit(site['uid'],key,need,self.inv)[0])
        saved=deepcopy(sim.state.to_dict())
        self.assertEqual(validate_sim_state(saved),[])
        for _ in range(4):
            ok,msg=sim.homestead.advance(site['uid'])
            self.assertTrue(ok,msg)
        self.assertNotIn('extension',site)
        self.assertIn('You enter',sim.interiors.enter(door_uid(site)))
        new=sim.interiors.current_plan()
        self.assertEqual(len(new.furniture),2)
        self.assertEqual(new.furniture[0].x,chest.x+6000)
        self.assertIs(sim.interiors.container_for_furniture(chest.uid),box)
        self.assertEqual(box.items,{'core:wood':2})
        self.assertEqual(validate_sim_state(sim.state.to_dict()),[])

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame')
    def test_build_escape_then_placement_preserves_selected_style(self):
        from worldseed.app import _building_menu
        ctx=SimpleNamespace(sim=self.sim,registry=self.sim.registry,player_id=1,entities=self.sim.entities)
        with patch.dict(os.environ,SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy'):
            term=PygameTerminal(800,520)
            term.enter()
            self.addCleanup(term.restore)
            before=deepcopy(self.sim.state.to_dict())
            keys=iter(('UI_ACTION:cabin_next','UI_ACTION:cabin_design','ESC','UI_ACTION:cabin_design',
                       'UI_ACTION:home:kind:storage','UI_ACTION:home:add:1:0','UI_ACTION:home:place'))
            def choose():
                token=next(keys)
                self.assertIn(token,{v for _,v in term._pointer_targets})
                rect=term.pg.Rect(term.screen.get_rect())
                self.assertTrue(all(rect.contains(r) for r,v in term._pointer_targets))
                return token
            term.read_key=choose
            _building_menu(ctx,term)
            self.assertEqual(term._homestead_placement['rooms'],((1,0,'storage'),))
            self.assertEqual(term._homestead_placement['style_id'],STYLE)
            self.assertEqual(before,self.sim.state.to_dict())
