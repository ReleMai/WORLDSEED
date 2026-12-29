"""Actual pointer dispatch through the old graphical atlas and local menus."""
import os
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.core.coords import WorldPos
from worldseed.systems.state import CreatureState
from worldseed.ui.atlas_map import open_atlas
from worldseed.ui.atlas_panel import _position
from worldseed.ui.pygame_terminal import PygameTerminal


@unittest.skipUnless(PygameTerminal.available(),"pygame optional")
class AtlasClicks(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,{"SDL_VIDEODRIVER":"dummy","SDL_AUDIODRIVER":"dummy"}))
        sim,db = prepared_engine(self,position=WorldPos(8,10))
        sim._ensure_nearby_world = lambda *a,**kw: None
        self.sim = sim
        self.ctx = app.GameContext(db,sim.registry,sim.world,sim.entities,sim,1)
        self.term = term = PygameTerminal(800,600)
        term.enter()
        self.addCleanup(term.restore)
        self.read = term.read_key

    def click(self,target,button=1,up=False):
        term = self.term
        pg = term.pg
        pos = (target if isinstance(target,tuple) else
               next(box.center for box,token in term._pointer_targets if token==target))
        pg.event.clear()
        kind = pg.MOUSEBUTTONUP if up else pg.MOUSEBUTTONDOWN
        pg.event.post(pg.event.Event(kind,button=button,pos=pos))
        return self.read()

    def test_explicit_release_commits_single_leg_then_zoom_returns_local(self):
        sim,term = self.sim,self.term
        minute = sim.clock.minute
        def events():
            yield self.click("ATLAS:travel")
            state = term._atlas_controls
            dest = _position(state.snapshot,term._atlas_rect,18,10)
            yield self.click(dest)
            self.assertEqual(sim.clock.minute,minute)
            yield self.click(dest,up=True)
            self.assertEqual(sim.player_pos,WorldPos(18,10))
            self.assertEqual(sim.clock.minute,minute+3)
            yield "ATLAS:wheel_in"
            self.fail("Zooming back into the local view should dismiss both routes")
        with patch.object(term,"read_key",side_effect=events()):
            open_atlas(term,sim)
        self.assertFalse(term._static_atlas_view)

    def test_right_click_returns_visible_actor_to_local_context_without_walking(self):
        sim,term = self.sim,self.term
        sim.state.creatures["doe"] = CreatureState("doe","core:deer",12,11,0,40)
        sim._refresh_combat_candidates()
        before = sim.state.to_dict()
        def events():
            yield self.click("ATLAS:travel")
            yield self.click("ATLAS_SPRITE:0",button=3)
        with patch.object(term,"read_key",side_effect=events()), \
             patch.object(app,"_present_game_frame") as redraw, \
             patch.object(app,"_world_context_menu",return_value="local") as local, \
             patch.object(sim.world.generator,"generate_chunk",side_effect=AssertionError):
            self.assertEqual(app._handle_menu(self.ctx,term,'m'),"local")
        local.assert_called_once_with(self.ctx,term,WorldPos(12,11))
        redraw.assert_called_once_with(term,self.ctx,None,cursor=WorldPos(12,11))
        self.assertEqual(sim.state.to_dict(),before)
        self.assertEqual(sim.player_pos,WorldPos(8,10))

    def test_sprint_does_not_resume_after_leaving_travel_overlay(self):
        from worldseed.sim.realtime import RealtimeSimulationDriver
        from worldseed.ui.live_panels import LivePanels
        sim,term = self.sim,self.term
        clock = RealtimeSimulationDriver(sim)
        term._live_panels = LivePanels(term,lambda:None,lambda dx,dy:None,clock)
        def events():
            term._held_movement[term.pg.K_w] = 1
            term._active_movement_key = term.pg.K_w
            yield "ATLAS:travel"
            self.assertTrue(clock.effective_paused)
            self.assertFalse(term._held_movement)
            pg = term.pg
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_d,mod=pg.KMOD_SHIFT,unicode="D"))
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_PAGEUP,unicode=""))
            yield self.read()
        with patch.object(term,"read_key",side_effect=events()):
            open_atlas(term,sim)
        self.assertFalse(clock.effective_paused)
        self.assertFalse(term._held_movement)
        self.assertIsNone(term._active_movement_key)
        self.assertEqual(sim.player_pos,WorldPos(8,10))
