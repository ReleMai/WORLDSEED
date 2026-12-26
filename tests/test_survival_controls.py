"""Retained GPU controls use detached presentation state even during focus changes."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from worldseed.entities.components import Vitals
from worldseed.sim.realtime import RealtimeSimulationDriver
from worldseed.ui import gpu_hud
from worldseed.ui.gpu_terminal import GpuTerminal
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.widgets import MenuRow


@unittest.skipUnless(PygameTerminal.available(), 'requires pygame-ce')
class SurvivalControlsTests(unittest.TestCase):
    def setUp(self):
        # Let pygame register its bundled DLLs before patching the SDL drivers.
        with patch.object(GpuTerminal, 'available', return_value=True):
            self.term = GpuTerminal(1280, 720)
        self.pg = self.term._native_pg
        env = patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy')
        env.start()
        self.addCleanup(env.stop)
        self.pg.init()
        self.addCleanup(self.pg.quit)
        self.term.screen = self.pg.display.set_mode((1280, 720))
        self.term._rebuild_fonts()
        self.term.clock = Mock()
        self.term._composite = Mock()
        self.term._snapshot = SimpleNamespace(interior=False)
        self.term._last_world = ()
        self.term.present_game = Mock(side_effect=AssertionError('unexpected world redraw'))

    def test_repeated_focus_loss_remembers_pause_owner_and_discards_elapsed_time(self):
        term, pg = self.term, self.pg
        driver = RealtimeSimulationDriver(SimpleNamespace(advance_realtime=Mock()))
        term.set_realtime_callback(driver.pump)
        for paused in (False, True):
            driver.resume(now=1)
            if paused:
                driver.pause()
            term._held_movement[pg.K_w] = 5
            term._active_movement_key = pg.K_w
            with term.pause_realtime():
                for _ in range(2):
                    term._filter_event(pg.event.Event(pg.WINDOWFOCUSLOST))
                self.assertTrue(driver.paused)
                self.assertFalse(term._held_movement)
                self.assertIsNone(term._active_movement_key)
                term._filter_event(pg.event.Event(pg.WINDOWFOCUSGAINED))
                self.assertEqual(driver.paused, paused)
                self.assertTrue(driver.effective_paused)
            self.assertEqual(driver.effective_paused, paused)
            self.assertEqual(driver.pump(now=driver._last or 10000), 0)
        driver.simulation.advance_realtime.assert_not_called()

    def test_alt_uses_cached_world_and_cannot_dismiss_or_replace_a_retained_panel(self):
        term, pg = self.term, self.pg
        down = pg.event.Event(pg.KEYDOWN, key=pg.K_LALT)
        up = pg.event.Event(pg.KEYUP, key=pg.K_LALT)
        term._filter_event(down)
        term._composite.assert_called_once_with()
        self.assertEqual(term._sight_overlay_keys, {pg.K_LALT})
        for presentation in ('inventory_unified', 'crafting_unified', 'world_context'):
            term.present_feature_menu(presentation, 'Panel', [MenuRow('entry','Entry')], 0)
            targets = list(term._pointer_targets)
            term._composite.reset_mock()
            for event in (up, down, up):
                self.assertEqual(term._filter_event(event).type, pg.NOEVENT)
            self.assertEqual(term._input_mode, 'ui')
            self.assertEqual(term._pointer_targets, targets)
            self.assertFalse(term._sight_overlay_keys)
            term._composite.assert_not_called()

    def test_gpu_idle_hints_restore_pixels_and_end_on_overlay_resize_or_focus_loss(self):
        term, pg = self.term, self.pg
        term._world_renderer, term._post, term._ui_gpu = Mock(), Mock(), Mock()
        sim = SimpleNamespace(state=SimpleNamespace(player_name='Tester'), clock=SimpleNamespace(label=lambda:'Noon'),
                              player_pos=SimpleNamespace(x=0, y=0, z=0))
        for dismissal in ('move', 'panel', 'focus', 'resize'):
            term._draw_chrome('WORLDSEED // LOCAL')
            side = pg.Rect(1110, 55, 146, 400)
            gpu_hud.draw_hud(term, side, sim, Vitals())
            original = pg.image.tobytes(term.screen.subsurface(side), 'RGB')
            term._last_mouse = term._hud_tooltips[2][0].center
            term._update_hud_tooltip_hover(100)
            term._animate_idle_effects(1299)
            self.assertIsNone(term._hud_tooltip_rect)
            term._animate_idle_effects(1300)
            self.assertTrue(side.contains(term._hud_tooltip_rect))
            self.assertNotEqual(original, pg.image.tobytes(term.screen.subsurface(side), 'RGB'))
            if dismissal == 'move':
                term._last_mouse = (0, 0)
                term._update_hud_tooltip_hover(1301)
                self.assertEqual(original, pg.image.tobytes(term.screen.subsurface(side), 'RGB'))
            elif dismissal == 'panel':
                term.present_feature_menu('inventory_unified', 'Pack', [MenuRow('__empty__','Empty')], 0)
                self.assertEqual(original, pg.image.tobytes(term._floating_backdrop.subsurface(side), 'RGB'))
            elif dismissal == 'focus':
                term._filter_event(pg.event.Event(pg.WINDOWFOCUSLOST))
                term._filter_event(pg.event.Event(pg.WINDOWFOCUSGAINED))
            else:
                term._resize(800, 520)
            self.assertIsNone(term._hud_tooltip_rect)
            self.assertIsNone(term._hud_tooltip_hover)

    def test_pack_popup_uses_the_clicked_stack_and_only_available_actions(self):
        term = self.term
        term._current_presentation = 'inventory_unified'
        rows = [MenuRow('wood', 'Wood'), MenuRow('fish', 'Fish')]
        data = {'items': {'wood': {'count': 5}, 'fish': {'count': 8, 'can_use': True, 'use_label': 'Eat'}},
                'selected_item_id': 'wood', 'action_amount': 4}
        before = deepcopy(data)
        with patch.object(term, '_paint_action_popup') as draw:
            for selected in (0, 1):
                term._ui_context = {'presentation': 'inventory_unified', 'index': selected}
                term._draw_item_context_popup(rows, data, selected)
                actions = {token: label for label, token in draw.call_args.args[3]}
                self.assertNotIn('UI_ACTION:store', actions)
                if selected == 0:
                    self.assertNotIn('UI_ACTION:use', actions)
                    self.assertEqual(actions['UI_ACTION:drop'], 'Drop x4')
                else:
                    self.assertEqual(actions['UI_ACTION:use'], 'Eat')
                    self.assertEqual(actions['UI_ACTION:drop'], 'Drop x1')
        self.assertEqual(data, before)

    def test_empty_and_filtered_lists_offer_guidance_without_phantom_rows(self):
        term = self.term
        for size in ((640, 480), (1280, 720), (1920, 1080)):
            term.screen = self.pg.Surface(size)
            for presentation, key, data, hint in (
                ('inventory_unified', '__empty__', {'items': {}}, 'Your pack is empty'),
                ('inventory_unified', '__empty__', {'items': {'core:wood': {}}}, 'No items in this category'),
                ('crafting_unified', '__none__', {'known_total': 0}, 'Discovery'),
                ('crafting_unified', '__none__', {'known_total': 3}, 'No matching recipes'),
            ):
                with self.subTest(size=size, presentation=presentation, hint=hint):
                    before = deepcopy(data)
                    with patch.object(term, '_panel_text', wraps=term._panel_text) as labels:
                        term.present_feature_menu(presentation, 'Panel', [MenuRow(key, 'Placeholder')],
                                                  0, data=data, total=1)
                    text = ' '.join(call.args[0] for call in labels.call_args_list)
                    self.assertIn(hint, text)
                    self.assertNotIn('1–1', text)
                    self.assertNotIn('Placeholder', text)
                    self.assertFalse(any(token.startswith('UI_SELECT:') for _, token in term._pointer_targets))
                    self.assertTrue(all(term.screen.get_rect().contains(rect) for rect, _ in term._pointer_targets))
                    self.assertEqual(data, before)
