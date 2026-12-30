"""The GPU backend runs the existing main application, UI and save boundary.

SDL offscreen/Mesa checks exercise real shaders and menus when optional graphics
dependencies are installed. They do not establish Windows hardware acceptance.
"""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools.reference_scene_fixtures import build_fixture, PreparedReferenceSimulation
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Position, Vitals
from worldseed.presentation.gl_worldspace import GPUBackendUnavailable
from worldseed.sim.commands import WaitCommand
from worldseed.sim.realtime import RealtimeSimulationDriver
from worldseed.systems.state import pos_key
from worldseed.ui.gpu_terminal import GpuTerminal
from worldseed.ui.startup import StartSelection


class GPUMainGameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not GpuTerminal.available():
            raise unittest.SkipTest('optional pygame/ModernGL dependencies unavailable')
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        directory = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.directory = Path(directory)
        self.report = self.directory / 'gpu-main.json'
        environment = {'SDL_AUDIODRIVER': 'dummy', 'WORLDSEED_GPU_REPORT': str(self.report),
                       'WORLDSEED_GPU_SMOKE_FRAMES': '0', 'WORLDSEED_GPU_SIZE': '960x720'}
        if sys.platform != 'win32':
            environment['SDL_VIDEODRIVER'] = 'offscreen'
        self.stack.enter_context(patch.dict(os.environ, environment))
        self.term = GpuTerminal(960, 720)
        pg = self.term._native_pg
        self.set_mode = self.stack.enter_context(patch.object(pg.display, 'set_mode', wraps=pg.display.set_mode))
        try:
            self.term.enter()
        except GPUBackendUnavailable as exc:
            if 'current desktop OpenGL version' in str(exc):
                self.skipTest(f'host lacks required native OpenGL 3.3: {exc}')
            raise
        except pg.error as exc:
            self.skipTest(f'optional SDL OpenGL window unavailable: {exc}')
        self.addCleanup(self.term.restore)
        self.fixture = build_fixture('camp', self.registry, self.directory,
                                     width=960, height=720, zoom=28)
        self.addCleanup(self.fixture.close)
        sim = self.fixture.sim
        self.ctx = app.GameContext(self.fixture.db, self.registry, self.fixture.world,
                                  sim.entities, sim, sim.player_id)
        pg.event.clear()

    def present(self):
        ctx = self.ctx
        self.term.present_game(ctx.registry, ctx.world, ctx.entities, ctx.sim,
                               ctx.player_id, 'Full main-game test')

    def test_opening_shot_uses_visible_world_and_restores_the_camera(self):
        from worldseed.ui.arrival import Shot
        self.fixture.guard_preparation()
        before = self.fixture.authority_fingerprint()
        shot = Shot(self.term, self.ctx)
        try:
            shot.frame(0)
            shot.frame(2.5)
            self.assertIsNotNone(self.term._post.arrival_viewport)
        finally:
            shot.close()
        self.assertIsNone(self.term._post.arrival_viewport)
        self.present()
        self.assertEqual(before, self.fixture.authority_fingerprint())

    def test_market_observers_count_real_submissions_without_world_writes(self):
        from tools.market_gpu import gpu_counts, monitor_gpu
        sim = self.ctx.sim
        self.fixture.guard_preparation()
        before = self.fixture.authority_fingerprint()
        monitor_gpu(self.term)
        sim.profiler.enabled = True
        self.present()
        counts = gpu_counts(self.term)
        self.assertEqual(counts['visible_player'], 1)
        self.assertGreater(counts['submitted_sprites'], 0)
        self.assertLessEqual(counts['submitted_sprites'], counts['submitted_quads'])
        stages = sim.profiler.snapshot()['stages']
        for name in ('gpu.display_flip', 'gpu.atmosphere', 'gpu.frame_limiter'):
            self.assertEqual(stages[name]['count'], 1)
        self.assertEqual(before, self.fixture.authority_fingerprint())

    def test_alt_does_not_draw_any_radius_or_mutate_the_world(self):
        ctx,term=self.ctx,self.term
        self.present()
        before=self.fixture.authority_fingerprint()
        commands=term._world_commands
        with patch.object(term, '_composite') as paint, patch(
                'worldseed.ui.gpu_terminal.capture_live_scene',side_effect=AssertionError('Alt recaptured world')):
            for key in (term.pg.K_LALT,term.pg.K_RALT):
                for event in (term.pg.KEYDOWN,term.pg.KEYUP):
                    self.assertEqual(term._filter_event(term.pg.event.Event(event,key=key)).type,term.pg.NOEVENT)
            paint.assert_not_called()
        with patch.object(term._world_renderer, 'draw', wraps=term._world_renderer.draw) as draw:
            term._composite()
            self.assertEqual(draw.call_args.args[0],commands)
        self.assertEqual(before,self.fixture.authority_fingerprint())


    def test_main_inventory_crafting_and_action_context_render_observationally_in_one_window(self):
        term, ctx = self.term, self.ctx
        before = self.fixture.authority_fingerprint()
        self.present()
        self.assertTrue(term._world_commands)
        self.assertTrue(term._snapshot.current_cells)
        self.assertIs(term.pg.display.get_surface(), term.screen)
        self.assertIsNot(term.screen, term._native_pg.display.get_surface())
        for method in (app._inventory_menu, app._crafting_menu,
                       app._action_palette, app._world_console):
            with self.subTest(menu=method.__name__), patch.object(term, 'read_key', return_value='ESC'):
                method(ctx, term)
            self.present()
        with patch.object(term, 'read_key', return_value='ESC'):
            app._world_context_menu(ctx, term, ctx.sim.player_pos)
        self.assertEqual(self.fixture.authority_fingerprint(), before)
        self.assertEqual(self.set_mode.call_count, 1)
        self.assertGreater(term._ui_gpu.uploads, 5)
        self.assertGreater(term._gpu_world_frames, 5)
        uploads = term._ui_gpu.uploads
        term._animate_idle_effects(term.pg.time.get_ticks() + 100)
        self.assertEqual(term._ui_gpu.uploads, uploads)
        term.restore()
        report = json.loads(self.report.read_text(encoding='utf-8'))
        self.assertEqual(report['backend'], 'gpu-main')
        self.assertEqual(report['source'], 'main-game')
        self.assertTrue(report['saved_world_support'])
        self.assertFalse(report['native_hardware_accepted'])

    def test_main_run_game_wait_uses_canonical_command_and_real_checkpoint_reload(self):
        ctx, term = self.ctx, self.term
        initial_minute = ctx.sim.clock.minute
        executed = []
        execute = ctx.sim.execute
        def record(command):
            executed.append(command)
            return execute(command)
        # The real run_game command dispatch, progress presentation, checkpoint,
        # database reopening and normal loader all remain active. Only startup
        # world realization is replaced by the prepared fixture subclass.
        with patch.object(term, 'read_key', side_effect=['.', 'QUIT']), \
             patch.object(ctx.sim, 'execute', side_effect=record):
            self.assertEqual(app.run_game(ctx, term), 'quit')
        self.assertEqual(len(executed), 1)
        self.assertIsInstance(executed[0], WaitCommand)
        self.assertEqual(ctx.sim.clock.minute, initial_minute + 10)
        self.assertIsNone(term._realtime_callback)
        self.assertIsNone(term._free_movement_callback)
        expected = {'position': asdict(ctx.entities.get(ctx.player_id, Position)),
                    'inventory': dict(ctx.entities.get(ctx.player_id, Inventory).items),
                    'vitals': asdict(ctx.entities.get(ctx.player_id, Vitals)),
                    'minute': ctx.sim.clock.minute, 'turn': ctx.sim.turn,
                    'name': ctx.sim.state.player_name,
                    'versions': {key: ctx.db.get_meta(key) for key in
                                 ('worldgen_version', 'resourcegen_version', 'hydrology_version')}}
        selection = StartSelection(ctx.db.path, False)
        with patch.object(app, 'Simulation', PreparedReferenceSimulation):
            loaded = app._load_context(selection, prepare_world=False)
        try:
            self.assertEqual(asdict(loaded.entities.get(loaded.player_id, Position)), expected['position'])
            self.assertEqual(loaded.entities.get(loaded.player_id, Inventory).items, expected['inventory'])
            self.assertEqual(asdict(loaded.entities.get(loaded.player_id, Vitals)), expected['vitals'])
            self.assertEqual(loaded.sim.clock.minute, expected['minute'])
            self.assertEqual(loaded.sim.turn, expected['turn'])
            self.assertEqual(loaded.sim.state.player_name, expected['name'])
            self.assertEqual({key: loaded.db.get_meta(key) for key in expected['versions']}, expected['versions'])
            self.assertEqual(loaded.db.verify(), [])
        finally:
            loaded.db.close()
        self.assertEqual(self.set_mode.call_count, 1)

    def test_native_input_modes_and_focus_loss_reuse_main_realtime_driver(self):
        term, pg = self.term, self.term.pg
        self.present()
        for key, expected in ((pg.K_RETURN, '\r'), (pg.K_TAB, '\t'), (pg.K_ESCAPE, 'ESC')):
            pg.event.clear()
            pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, unicode=expected))
            self.assertEqual(term.read_key(), expected)
        driver = RealtimeSimulationDriver(self.ctx.sim)
        driver.resume()
        term.set_realtime_callback(driver.pump)
        term._held_movement[pg.K_d] = 1
        term._active_movement_key = pg.K_d
        term._filter_event(pg.event.Event(pg.WINDOWFOCUSLOST))
        self.assertTrue(driver.paused)
        self.assertFalse(term._held_movement)
        self.assertIsNone(term._active_movement_key)
        self.assertFalse(term._pump_realtime())
        rejected = term._filter_event(pg.event.Event(pg.KEYDOWN, key=pg.K_d, unicode='d'))
        self.assertEqual(rejected.type, pg.NOEVENT)
        term._filter_event(pg.event.Event(pg.WINDOWFOCUSGAINED))
        self.assertFalse(driver.paused)
        term.set_realtime_callback(None)
        self.assertEqual(self.set_mode.call_count, 1)

    def test_emerging_street_keeps_its_post_mask_after_sprite_cache_turnover(self):
        from worldseed.systems.exterior_memory import observe_exterior
        term, sim = self.term, self.ctx.sim
        player = sim.player_pos
        observe_exterior(sim, ((player.x, player.y, player.z),))
        sim._visible_tile_set.discard(pos_key(player.x, player.y, player.z))
        before = self.fixture.authority_fingerprint()
        renderer, post = term._world_renderer, term._post
        present = post.present

        def after_uploads(fx, **kwargs):
            self.assertIsNotNone(kwargs["weather_window"])
            # Model total turnover between the world draw and post pass,
            # without uploading hundreds of unique town assets in CI.
            renderer.bank.close()
            return present(fx, **kwargs)

        with patch.object(post, "present", side_effect=after_uploads) as compose:
            self.present()
        compose.assert_called_once()
        self.assertEqual(self.fixture.authority_fingerprint(), before)

    def test_scaled_world_menu_and_mouse_share_one_gpu_viewport(self):
        from worldseed.ui.display_settings import change
        term, pg = self.term, self.term.pg
        before = self.fixture.authority_fingerprint()
        for scale in (90, 110, 100):
            self.assertEqual(change(term,'gui_scale',scale),'')
            self.present()
            self.assertEqual(term._gl.viewport, (0,0,960,720))
            self.assertEqual(term.screen.get_size(), (round(96000/scale), round(72000/scale)))
            button = next(rect for rect,token in term._pointer_targets if token == 'UI_JOURNAL')
            point = round(button.centerx*960/term.width), round(button.centery*720/term.height)
            event = term._filter_event(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=point))
            self.assertEqual(term._hit_token(event.pos), 'UI_JOURNAL')
        self.assertEqual(self.fixture.authority_fingerprint(), before)
        self.assertEqual(self.set_mode.call_count, 1)

    def test_main_pointer_cannot_open_remembered_content_and_resize_preserves_window(self):
        term, sim, pg = self.term, self.ctx.sim, self.term.pg
        player = sim.player_pos
        from worldseed.systems.exterior_memory import observe_exterior
        observe_exterior(sim, ((player.x,player.y,player.z),))
        sim._visible_tile_set.discard(pos_key(player.x, player.y, player.z))
        self.present()
        cell = (player.x, player.y, player.z)
        self.assertIn(cell, term._snapshot.remembered_cells)
        self.assertNotIn(cell, term._snapshot.current_cells)
        remembered = next(row for row in term._world_commands
                          if row.visual_id == f'ground:{cell[2]}:{cell[0]}:{cell[1]}')
        self.assertTrue(remembered.remembered)
        self.assertEqual(remembered.opacity, 1.)
        before = self.fixture.authority_fingerprint()
        context = term._hover_context
        point = (round(context['grid_x'] + (player.x + .5) * context['tile_px']),
                 round(context['grid_y'] + (player.y + .5) * context['tile_px']))
        self.assertTrue(context['used'].collidepoint(point))
        pg.event.clear()
        pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=3, pos=point))
        pg.event.post(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode=''))
        self.assertEqual(term.read_key(), 'ESC')
        self.assertEqual(self.fixture.authority_fingerprint(), before)
        term._resize(640, 480)
        self.present()
        self.assertEqual(term.screen.get_size(), (640, 480))
        self.assertEqual((term._ui_gpu.width, term._ui_gpu.height), (640, 480))
        self.assertTrue(term.screen.get_rect().contains(term._gpu_viewport))
        self.assertEqual(self.set_mode.call_count, 1)

    def test_entered_interior_uses_gpu_scene_and_main_context_ui_without_outdoor_reads(self):
        directory = self.directory / 'interior'
        directory.mkdir()
        fixture = build_fixture('interior', self.registry, directory,
                                width=960, height=720, zoom=28)
        self.addCleanup(fixture.close)
        sim, term = fixture.sim, self.term
        context = app.GameContext(fixture.db, self.registry, fixture.world,
                                  sim.entities, sim, sim.player_id)
        before = fixture.authority_fingerprint()
        def unexpected(*args, **kwargs):
            raise AssertionError('interior presentation queried outdoor terrain')
        with patch.object(fixture.world, 'tile_at', side_effect=unexpected), \
             patch.object(fixture.world, 'prepared_tile_at', side_effect=unexpected):
            term.present_game(context.registry, context.world, context.entities,
                              sim, context.player_id, 'Entered main-game interior')
        self.assertIsNotNone(term._snapshot.interior_scene)
        self.assertTrue(term._world_commands)
        self.assertIsNotNone(term._interior_context)
        self.assertIsNone(term._hover_context)
        fx = term._snapshot.atmosphere(1.)
        self.assertEqual((fx.rain, fx.snow, fx.fog, fx.cloud), (0., 0., 0., 0.))
        actor = sim.interiors.player_presence()
        with patch.object(term, 'read_key', return_value='ESC'):
            self.assertEqual(app._interior_context_menu(context, term, actor.x, actor.y), app.UI_BACK)
        self.assertEqual(fixture.authority_fingerprint(), before)
        self.assertEqual(self.set_mode.call_count, 1)


    def test_main_hud_help_drag_and_interior_hover_are_observational_in_one_gpu_window(self):
        from worldseed.ui.gpu_hud import help_popup_open
        from worldseed.ui.interior_view import refresh_hover
        term, pg, sim = self.term, self.term.pg, self.ctx.sim
        before = self.fixture.authority_fingerprint()
        minute = sim.clock.minute
        self.present()
        self.assertEqual([name.split()[0] for _, name, _ in term._hud_tooltips[:4]],
                         ['Health', 'Stamina', 'Food', 'Water'])
        driver = RealtimeSimulationDriver(sim)
        driver.resume(now=1.)
        term.set_realtime_callback(driver.pump)
        self.addCleanup(term.set_realtime_callback, None)
        self.assertIn('UI_JOURNAL', {token for _, token in term._pointer_targets})
        term._held_movement[pg.K_d] = 1
        term._active_movement_key = pg.K_d
        result = term._filter_event(pg.event.Event(pg.KEYDOWN, key=pg.K_SLASH, unicode='?'))
        self.assertEqual(result.type, pg.NOEVENT)
        self.assertTrue(help_popup_open(term))
        self.assertFalse(term._held_movement)
        self.assertEqual(driver._pause_depth, 1)
        self.assertFalse(term._pump_realtime())
        self.assertEqual(driver.pump(now=1000.), 0)
        self.assertEqual(term._filter_event(pg.event.Event(pg.KEYDOWN, key=pg.K_w, unicode='w')).type, pg.NOEVENT)
        term._filter_event(pg.event.Event(pg.WINDOWFOCUSLOST))
        self.assertTrue(driver.paused)
        term._filter_event(pg.event.Event(pg.WINDOWFOCUSGAINED))
        self.assertFalse(driver.paused)
        self.assertTrue(help_popup_open(term))
        self.assertEqual(driver._pause_depth, 1)
        self.assertFalse(term._pump_realtime())
        window = term._gpu_help_window
        original = window.rect.copy()
        anchor = (original.x + 15, original.y + 15)
        for event in (pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=anchor),
                      pg.event.Event(pg.MOUSEMOTION, pos=(80, 110)),
                      pg.event.Event(pg.MOUSEBUTTONUP, button=1, pos=(80, 110))):
            self.assertEqual(term._filter_event(event).type, pg.NOEVENT)
        self.assertNotEqual(window.rect.topleft, original.topleft)
        self.assertLess(window.rect.width, term.width)
        self.assertLess(window.rect.height, term.height)
        evidence = Path(os.environ.get('WORLDSEED_RECOVERY_EVIDENCE', str(self.directory)))
        capture = evidence / 'gpu-main-hud-controls.png'
        with patch.dict(os.environ, {'WORLDSEED_GPU_SCREENSHOT': str(capture)}):
            self.assertEqual(term._filter_event(pg.event.Event(pg.KEYDOWN, key=pg.K_F12, unicode='')).type, pg.NOEVENT)
        self.assertTrue(capture.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertEqual(term._filter_event(pg.event.Event(pg.KEYDOWN, key=pg.K_ESCAPE, unicode='')).type, pg.NOEVENT)
        self.assertFalse(help_popup_open(term))
        self.assertEqual(driver._pause_depth, 0)
        for expected in (True, False):
            self.assertEqual(term._filter_event(pg.event.Event(pg.KEYDOWN, key=pg.K_SLASH, unicode='?')).type, pg.NOEVENT)
            self.assertEqual(help_popup_open(term), expected)
        self.assertEqual(sim.clock.minute, minute)
        self.assertEqual(self.fixture.authority_fingerprint(), before)
        term.set_realtime_callback(None)

        directory = self.directory / 'hover-interior'; directory.mkdir()
        fixture = build_fixture('interior', self.registry, directory, width=960, height=720, zoom=28)
        self.addCleanup(fixture.close)
        interior_before = fixture.authority_fingerprint()
        term.present_game(self.registry, fixture.world, fixture.sim.entities,
                          fixture.sim, fixture.sim.player_id, 'GPU interior hover regression')
        context = term._interior_context
        # The world extends behind the opaque HUD. Probe a fully exposed
        # silhouette so the initial alpha observes the world overlay.
        region = next(row for row in context['object_regions']
                      if row['rect'].width >= 5 and row['rect'].height >= 5
                      and row['rect'].collidelist(term._field_regions) == -1)
        point = (region['rect'].centerx, region['rect'].top + 1)
        self.assertEqual(term.screen.get_at(point).a, 0)
        term._last_mouse = region['rect'].center
        # Cover the same pick target. A HUD hit must leave the room alone.
        with patch.object(term, '_field_regions', [*term._field_regions, region['rect']]):
            refresh_hover(term)
            self.assertIsNone(context['hover_uid'])
            self.assertEqual(term.screen.get_at(point).a, 0)
        refresh_hover(term)
        self.assertEqual(context['hover_uid'], region['uid'])
        self.assertGreater(term.screen.get_at(point).a, 0)
        used = context['used']
        empty = next((x, y) for y in range(used.top + 1, used.bottom, 10)
                     for x in range(used.left + 1, used.right, 10)
                     if all(not row['rect'].inflate(6, 6).collidepoint((x, y)) for row in context['object_regions']))
        term._last_mouse = empty
        refresh_hover(term)
        self.assertIsNone(context['hover_uid'])
        self.assertEqual(term.screen.get_at(point).a, 0)
        self.assertEqual(fixture.authority_fingerprint(), interior_before)
        self.assertEqual(self.set_mode.call_count, 1)
