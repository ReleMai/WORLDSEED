"""Bulk field orders must amount to the same legal single-plant operations."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Box
from unittest import TestCase
from unittest.mock import patch

from tools.reference_scene_fixtures import build_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.sim.realtime import RealtimeSimulationDriver
from worldseed.systems import field_orders as orders
from worldseed.systems.state import CropPlot, pos_key
from worldseed.ui import field_orders as ui
from worldseed.ui.auto_pickup import walk_to_visible_target
from worldseed.ui.session import NavigationStack, RouteState


class FieldOrders(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        path = self.enterContext(TemporaryDirectory())
        fixture = build_fixture('camp',self.registry,Path(path),width=640,height=480,zoom=28)
        self.addCleanup(fixture.close)
        self.sim = sim = fixture.sim
        self.start = p = sim.player_pos
        self.cells = [(p.x+i,p.y) for i in range(3)]
        for x,y in self.cells:
            key = pos_key(x,y,p.z)
            sim.visible_tiles_set.add(key)
            sim.state.crops[key] = CropPlot('core:wheat',x,y,p.z,0,mature=True,weeds=12,player_sown=True)

    def choose(self, action):
        return orders.select(self.sim,self.cells[-1],self.cells[0],action)

    def work(self,action,chosen):
        return orders.execute(self.sim,self.sim.player_id,action,chosen,
                              walk_to_visible_target,lambda: False)

    def test_drag_moves_and_charges_each_operation(self):
        sim = self.sim
        before = sim.state.to_dict()
        plots, skipped = self.choose('weed')
        self.assertEqual(before,sim.state.to_dict())
        self.assertEqual((len(plots),skipped),(3,0))
        minute = sim.clock.minute
        report = self.work('weed',plots)
        self.assertIn('3/3',report)
        self.assertEqual(sim.player_pos,self.start.moved(2,0))
        self.assertGreater(sim.clock.minute,minute)
        self.assertTrue(all(not plot.weeds for plot in plots.values()))
        inv = sim.entities.get(sim.player_id,Inventory)
        old = inv.count('core:wheat_seed')
        self.assertIn('3/3',self.work('harvest',self.choose('harvest')[0]))
        self.assertGreater(inv.count('core:wheat_seed'),old)
        self.assertEqual(self.choose('harvest')[0],{})

    def test_no_hidden_or_stolen_plants_and_no_replacement(self):
        sim = self.sim
        sim.visible_tiles_set.remove(pos_key(*self.cells[-1],0))
        with patch.object(orders.harvest_rights,'permission',return_value=('theft',None,'','')):
            self.assertEqual(self.choose('harvest'),({},2))
        plots,_ = self.choose('harvest')
        key = pos_key(*self.cells[1],0)
        replacement = replace(plots[self.cells[1]])
        sim.state.crops[key] = replacement
        self.assertIn('1/2',self.work('harvest',plots))
        self.assertIs(sim.state.crops[key],replacement)
        self.assertEqual(sim.player_pos,self.start)
        self.assertIsNone(orders.select(sim,(-100,-100),(100,100),'weed'))

    def test_skips_changes_during_walk_and_cancels_on_threat(self):
        sim = self.sim
        plants = self.choose('weed')[0]
        def walk(*args, **kwargs):
            plants[self.cells[1]].weeds = 0
            return walk_to_visible_target(*args,**kwargs)
        self.assertIn('2/3',orders.execute(sim,sim.player_id,'weed',plants,walk,lambda:False))
        minute = sim.clock.minute
        with patch.object(sim,'combat_active',return_value=True):
            self.assertIn('0/3',self.work('harvest',plants))
        self.assertEqual(sim.clock.minute,minute)

    def test_escape_preserves_context_row_and_timer(self):
        import pygame as pg
        nav = NavigationStack(RouteState('menu','Actions',3,1))
        driver = RealtimeSimulationDriver(self.sim)
        driver.set_speed(2)
        context = Box(sim=self.sim)
        term = Box(_time_driver=driver,pg=Box(event=Box(wait=lambda:pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE)),
                                             QUIT=pg.QUIT,WINDOWCLOSE=pg.WINDOWCLOSE,KEYDOWN=pg.KEYDOWN,K_ESCAPE=pg.K_ESCAPE,
                                             WINDOWFOCUSLOST=pg.WINDOWFOCUSLOST,VIDEORESIZE=pg.VIDEORESIZE,
                                             WINDOWRESIZED=pg.WINDOWRESIZED),screen=pg.Surface((100,100)),
                   _hover_context={'used':pg.Rect(0,0,100,100)})
        before = self.sim.state.to_dict()
        with patch('worldseed.app._present_game_frame'),patch.object(ui,'_draw'):
            self.assertIsNone(ui.run(context,term,nav,'weed'))
        self.assertEqual((nav.depth,nav.current.selected,nav.current.scroll,driver.speed),(1,3,1,2))
        self.assertFalse(driver.effective_paused)
        self.assertEqual(before,self.sim.state.to_dict())

    def test_negative_coordinates_and_priority(self):
        view = dict(grid_x=95, grid_y=23, tile_px=20, left=-4, top=5)
        self.assertEqual(ui._cell(view,(94,63)),(-5,7))
        self.assertEqual(orders.rank(-2,3,[(2,3),(-3,4),(-2,3)]),[12,4,0])
