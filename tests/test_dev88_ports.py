"""Deck, ship and workbench checks against real inventory and movement."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tests.test_homestead_access import reload_engine
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import DiscoveryPotCommand, MoveCommand, PlaceBlueprintCommand
from worldseed.systems import ports
from worldseed.systems.swimming import exposure
from worldseed.ui.discovery import discovery_data
from worldseed.ui.pygame_terminal import PygameTerminal

PARTS=((1,0,'crate'),(-1,0,'net'),(0,-1,'rack'),(0,-2,'skiff'))


class QuaysideTests(unittest.TestCase):
    def setUp(self):
        self.sim,self.db=prepared_engine(self,position=WorldPos(11,13,0))
        sim=self.sim
        self.inv=sim.entities.get(1,Inventory)
        for x in range(8,16):
            for y in range(7,13):
                sim.world.set_terrain(WorldPos(x,y,0),'core:water')
        sim._ensure_nearby_world=lambda *args,**kwargs:None

    def test_rotated_drafts_charge_once_block_land_and_require_connected_water(self):
        sim=self.sim
        for iid,n in ports.cost(sim.registry,PARTS).items():
            self.inv.add(iid,n)
        before=deepcopy(sim.state.to_dict()),dict(self.inv.items)
        self.assertTrue(ports.preview(sim,11,12,2,PARTS)[0])
        self.assertTrue(ports.preview(sim,11,11,0,PARTS)[0])
        self.assertTrue(ports.preview(sim,11,12,0,((3,0,'net'),))[0])
        self.assertTrue(ports.preview(sim,11,12,0,((1,0,'skiff'),(2,0,'crate')))[0])
        self.assertEqual(ports.preview(sim,11,12,0,PARTS)[0],"")
        self.assertEqual(before,(sim.state.to_dict(),self.inv.items))
        self.assertFalse(sim.building.place('core:port_deck',sim.player_pos,self.inv)[0])
        result=sim.execute(PlaceBlueprintCommand(1,ports.STYLE,11,12,0,PARTS))
        self.assertTrue(result.work_completed,sim.log[-1].message)
        self.assertEqual(self.inv.count('core:wood'),3)
        self.assertEqual(self.inv.count('core:plant_cordage'),0)
        self.assertEqual(len(sim.state.structures),5)
        crate=sim.building.container_at(WorldPos(12,12,0))
        self.assertTrue(sim.building.store(crate,self.inv,'core:wood',1)[0])
        self.assertIn('core:drying_rack',sim._player_station_ids())
        self.assertEqual(sim.fishing.gear_for(self.inv,'net',WorldPos(10,12,0)).implement_id,'core:port_net')
        self.assertEqual(exposure(sim,WorldPos(11,12,0)).mode,'dry')
        other,_=reload_engine(self,sim,self.db)
        self.assertEqual(other.building.container_at(WorldPos(12,12,0)).items['core:wood'],1)
        self.assertEqual(other.building.structure_at(WorldPos(11,10,0)).structure_id,ports.SHIP)

    def test_sail_without_swimming_or_creating_a_second_boat(self):
        sim=self.sim
        self.inv.items={'core:wood':8,'core:plant_cordage':2}
        cmd=PlaceBlueprintCommand(1,ports.STYLE,11,12,0,((0,-1,'skiff'),))
        self.assertTrue(sim.execute(cmd).work_completed)
        self.assertFalse(sim.execute(cmd).work_completed)
        self.assertEqual(len(sim.state.structures),2)
        for step in (-1,-1,-1,1,1,1):
            sim.execute(MoveCommand(1,0,step))
            self.assertEqual(exposure(sim,sim.player_pos).mode,'dry')
        self.assertEqual(sim.player_pos,WorldPos(11,13,0))
        self.assertEqual(len(sim.state.structures),2)
        self.assertEqual(sim.building.structure_at(WorldPos(11,11,0)).structure_id,ports.SHIP)

    def test_sprint_pays_for_distance_not_frames_or_idle_time(self):
        sim=self.sim
        v=sim.entities.get(1,Vitals)
        start=v.stamina
        for _ in range(3):sim.update_free_movement(.05,0,0,True)
        self.assertEqual(v.stamina,start)
        sim.set_free_movement_enabled(True)
        for _ in range(12):sim.update_free_movement(.016,1,0,True)
        self.assertLess(v.stamina,start)
        v.stamina=0
        sim.update_free_movement(.03,1,0,True)
        self.assertEqual(v.stamina,0)

    def test_workshop_signatures_accept_real_samples_and_repeated_clay_clues(self):
        sim=self.sim
        sim.state.player_crafting_discovery_enabled=True
        sim.state.player_discovered_recipes=[]
        wheel='core:pottery_wheel'
        sim._player_station_ids=lambda:{wheel}
        clay='core:clay_lump'
        self.inv.add(clay,4)
        samples=(clay,clay)
        sim.state.player_crafting_hints=[dict(item_id=clay,recipe_id='core:throw_clay_pot',station_id=wheel)]
        self.assertEqual(discovery_data(sim,sim.registry,self.inv,samples,{wheel},'')['discovery_station'],wheel)
        sim.execute(DiscoveryPotCommand(1,samples,''))
        self.assertIn('core:throw_clay_pot',sim.state.player_discovered_recipes)
        sim.state.player_discovered_recipes=[]
        from worldseed.systems.workshops import STATION_PIECE_ALIASES
        for recipe in sim.registry.recipes.values():
            if not recipe.station:continue
            with self.subTest(recipe=recipe.id):
                self.assertIn(recipe.station,STATION_PIECE_ALIASES.values())
                if recipe.knowledge:sim.state.player_knowledge.append(recipe.knowledge)
                items=[]
                for token in sim.crafting.discovery_signature(recipe):
                    iid=next(i.id for i in sim.registry.items.values() if token[4:] in i.tags) if token.startswith('tag:') else token
                    self.inv.add(iid,1)
                    items.append(iid)
                self.assertIn(recipe,sim.crafting.pot_candidates(tuple(items),self.inv,recipe.station))

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame')
    def test_port_designer_uses_shared_sockets_and_can_go_back(self):
        from worldseed.app import _building_menu
        ctx=SimpleNamespace(sim=self.sim,registry=self.sim.registry,player_id=1,entities=self.sim.entities)
        with patch.dict(os.environ,SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy'):
            term=PygameTerminal(800,520)
            term.enter()
            self.addCleanup(term.restore)
            keys=iter(('UI_ACTION:cabin_other','ESC','UI_ACTION:port_design','ESC','UI_ACTION:port_design',
                       'UI_ACTION:home:kind:net','UI_ACTION:home:add:1:0','UI_ACTION:home:place'))
            def choose():
                token=next(keys)
                self.assertIn(token,{v for _,v in term._pointer_targets})
                self.assertTrue(all(term.screen.get_rect().contains(r) for r,v in term._pointer_targets))
                return token
            term.read_key=choose
            _building_menu(ctx,term)
            self.assertEqual(term._homestead_placement['rooms'],((1,0,'net'),))
            self.assertEqual(term._homestead_placement['style_id'],ports.STYLE)
            self.assertFalse(self.sim.state.structures)
