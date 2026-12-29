"""Display choices are local, reversible and independent of game input."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from worldseed.ui import display_settings as display, startup_options as options
from worldseed.ui.pygame_terminal import PygameTerminal


class DisplayTests(unittest.TestCase):
    def test_auto_and_supported_choices_match_current_monitor(self):
        term = SimpleNamespace(width=1280, height=800)
        pg = Mock(FULLSCREEN=1, RESIZABLE=2, NOFRAME=4)
        pg.display.get_desktop_sizes.return_value = [(2560, 1440)]
        pg.display.get_window_size.return_value = (2560, 1440)
        pg.display.list_modes.return_value = [(320, 240), (1920, 1080), (2560, 1440), (3840, 2160)]
        with patch.object(options, 'read_settings', return_value={'resolution':'3840x2160', 'gui_scale':0}):
            display.open_window(term, pg)
        pg.display.set_mode.assert_called_once_with((2560, 1440), pg.FULLSCREEN)
        self.assertEqual(term.display_options, display.DEFAULTS)
        self.assertEqual(display.choices(term, 'resolution'), ('Auto', '1920x1080', '2560x1440'))
        windowed = display.choices(term, 'resolution', 'Windowed')
        self.assertNotIn('2560x1440', windowed)
        self.assertIn('1600x900', windowed)

    def test_rejected_borderless_start_falls_back_to_a_window(self):
        term = SimpleNamespace(width=1280, height=800)
        pg = Mock(FULLSCREEN=1, RESIZABLE=2, NOFRAME=4, error=RuntimeError)
        pg.display.get_desktop_sizes.return_value = [(1920, 1080)]
        pg.display.list_modes.return_value = -1
        pg.display.get_window_size.return_value = (1536, 864)
        pg.Window.from_display_module.return_value.set_fullscreen.side_effect = RuntimeError
        with patch.object(options, 'read_settings', return_value={'mode': 'Windowed fullscreen'}):
            self.assertEqual(display.open_window(term, pg), (1536, 864))
        self.assertEqual(term.display_options['mode'], 'Windowed')
        pg.display.set_mode.assert_called_with((1536, 864), pg.RESIZABLE)

    def test_transitions_retain_one_window(self):
        pg = Mock()
        window = pg.Window.from_display_module.return_value
        term = SimpleNamespace(_desktop=(1920,1080))
        for mode in display.MODES:
            display._switch(term, pg, dict(mode=mode, resolution='Auto'))
            if mode == 'Windowed':
                self.assertTrue(window.resizable)
                self.assertEqual(window.size, (1536,864))
            else:
                window.set_fullscreen.assert_called_with(desktop=mode == 'Windowed fullscreen')
        pg.display.set_mode.assert_not_called()

    def test_game_settings_repaint_after_scale_without_advancing_or_saving(self):
        from worldseed import app
        from worldseed.ui.live_panels import LivePanels
        sim = SimpleNamespace(state=SimpleNamespace(
            ui_color=True, ui_unicode=False, offline_policy='off', ui_density='dense',
            player_stealth_mode=False))
        ctx = SimpleNamespace(sim=sim, player_id=1, registry=None, world=None, entities=None)
        term = Mock(display_options={'gui_scale':100})
        normal_draw = Mock()
        term._live_panels = LivePanels(term, normal_draw, Mock(), Mock())
        with patch.object(app, '_stack_menu', side_effect=['gui_scale', None]), \
                patch.object(options,'change_option',return_value='') as change:
            app._settings(ctx,term)
        change.assert_called_once_with(term,'gui_scale',1)
        term.present_game.assert_called_once()
        normal_draw.assert_not_called()

    def test_output_limits_preserve_aspect_and_keep_camera_independent(self):
        term = SimpleNamespace(display_options=dict(display.DEFAULTS, gui_scale=125))
        term.width, term.height = display.logical_size(term, 1600, 900)
        self.assertEqual((term.width, term.height), (1280,720))
        self.assertEqual(display.camera_pixels(term, 40), 32)
        self.assertEqual(display.logical_size(term, 7680,2160), (3840,1080))
        self.assertEqual(display.logical_size(term, 800,520), (800,520))


@unittest.skipUnless(PygameTerminal.available(), 'pygame-ce required')
class PointerTests(unittest.TestCase):
    def test_scaled_menu_input_matches_retained_targets_and_persists(self):
        from worldseed.ui.widgets import MenuRow
        with TemporaryDirectory() as temp, patch.dict(os.environ, SDL_VIDEODRIVER='dummy',
                                                     SDL_AUDIODRIVER='dummy'):
            path = Path(temp)/'prefs.json'
            with patch.object(options, 'OPTIONS_PATH', path):
                term = PygameTerminal(1600,900)
                term.enter()
                try:
                    pg = term.pg
                    self.assertEqual(options.change_option(term,'gui_scale',1), '')
                    self.assertEqual(options.change_option(term,'gui_scale',1), '')
                    self.assertEqual(term.screen.get_size(), (1280,720))
                    self.assertEqual(json.loads(path.read_text())['gui_scale'],125)
                    with patch.object(pg.mouse,'set_visible',wraps=pg.mouse.set_visible) as visible:
                        term.present_menu('Options', [MenuRow(str(i), f'Row {i}') for i in range(4)], 1)
                        for rect, token in term._pointer_targets:
                            x,y = (round(v*1.25) for v in rect.center)
                            for kind in (pg.MOUSEMOTION, pg.MOUSEBUTTONDOWN, pg.MOUSEBUTTONUP):
                                pg.event.post(pg.event.Event(kind, pos=(x,y), button=1))
                                event = pg.event.get(kind)[-1]
                                self.assertEqual(term._hit_token(event.pos), token)
                            term._last_mouse = rect.center
                            term._animate_menu_effects(160, force=True)
                        self.assertTrue(pg.mouse.get_visible())
                        self.assertFalse(any(not call.args[0] for call in visible.call_args_list))
                finally:
                    term.restore()
