"""Survival feedback on the main GPU sidebar and its compact fallback."""
from copy import deepcopy
import os
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from worldseed.core.clock import GameClock
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory, Vitals
from worldseed.entities.store import EntityStore
from worldseed.sim.realtime import RealtimeSimulationDriver
from worldseed.ui import gpu_hud
from worldseed.ui.pygame_terminal import PygameTerminal


class ReserveTests(unittest.TestCase):
    def test_full_low_and_damage_boundaries_are_remaining_amounts(self):
        for value, severity in ((100, ''), (26, ''), (25, 'LOW'), (6, 'LOW'), (5, 'DANGER'), (0, 'DANGER')):
            with self.subTest(reserve=value):
                vitals = Vitals(hunger=100-value, thirst=100-value)
                before = deepcopy(vitals)
                food, water = gpu_hud.vital_bars(vitals)[2:]
                for meter, name in ((food, 'Food'), (water, 'Water')):
                    self.assertEqual(meter.label, f'{name} reserve {value}/100')
                    self.assertEqual(meter.fraction, value / 100)
                    self.assertEqual(meter.warning, severity)
                    if severity == 'DANGER':
                        self.assertIn('lose HP each hour', meter.detail)
                    elif severity:
                        self.assertIn('cannot restore HP', meter.detail)
                self.assertIn('E · Choose food', food.detail)
                self.assertIn('Survival > Drink', water.detail)
                self.assertEqual(vitals, before)


@unittest.skipUnless(PygameTerminal.available(), 'requires pygame-ce')
class SidebarTests(unittest.TestCase):
    def setUp(self):
        self.term = PygameTerminal(1280, 720)
        self.enterContext(patch.dict(os.environ, SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy'))
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.term._input_mode = 'world'
        self.sim = SimpleNamespace(clock=GameClock(12*60+17), player_pos=WorldPos(12, 24),
                                   state=SimpleNamespace(player_name='Traveller'), log=[])

    def test_wake_forecast_has_a_separate_line_above_the_actions(self):
        from worldseed.ui.widgets import MenuRow
        term = self.term
        rows = [MenuRow(str(hours), f'Rest {hours} h') for hours in (1, 4, 8)]
        def first_row(subtitle):
            term._pointer_targets.clear()
            term.present_menu('REST / SLEEP', rows, 0, subtitle=subtitle)
            buttons = [r for r, k in term._pointer_targets if k.startswith('UI_SELECT:')]
            self.assertEqual(len(buttons), 3)
            self.assertTrue(all(term._menu_nav_rect.contains(r) for r in buttons))
            return buttons[0].top - term._menu_nav_rect.top
        label = 'Brush Lean-To · sheltered · Recovery blocked. Eat.'
        self.assertGreaterEqual(first_row(label + '\nEstimated reserves on waking') - first_row(label),
                                term.small_font.get_height())

    def test_label_and_track_share_one_readable_hint_without_overlapping_controls(self):
        term = self.term
        for width, height in ((146, 380), (162, 405), (302, 645)):
            with self.subTest(width=width):
                side = term.pg.Rect(0, 0, width, height)
                term._pointer_targets.clear()
                term._hud_tooltips.clear()
                vitals = Vitals(hunger=75, thirst=96, body_temp=41)
                before = deepcopy((vitals, self.sim))
                with patch.object(gpu_hud, '_text', wraps=gpu_hud._text) as text:
                    gpu_hud.draw_hud(term, side, self.sim, vitals)
                labels = [str(call.args[1]) for call in text.call_args_list]
                self.assertTrue(any(label.endswith('12:17 PM') for label in labels))
                self.assertTrue(any(label.endswith('1×') for label in labels))
                self.assertIn('LOW', labels)
                self.assertIn('DANGER', labels)
                if width >= 300:
                    self.assertIn('Cold · Body 41/100', labels)
                    self.assertIn('E · Choose food to eat', labels)
                    self.assertIn('Enter > Survival > Drink', labels)
                for box, title, _ in term._hud_tooltips[2:4]:
                    self.assertFalse(any(box.colliderect(area) for area, _ in term._pointer_targets))
                    self.assertLessEqual(term.small_font.size(title)[0], width - 20)
                    term._last_mouse = (box.x+3, box.top+1)
                    term._update_hud_tooltip_hover(100)
                    term._last_mouse = (box.x+3, box.bottom-2)
                    term._update_hud_tooltip_hover(1200)
                    self.assertTrue(term._tick_hud_tooltip(1300, update_display=False))
                    self.assertTrue(side.contains(term._hud_tooltip_rect))
                    self.assertFalse(box.colliderect(term._hud_tooltip_rect))
                    term._dismiss_hud_tooltip(update_display=False)
                self.assertEqual(before, (vitals, self.sim))

    def test_pause_glyph_fallback_has_readable_action_in_both_states(self):
        term = self.term
        for paused, action in ((False, 'Pause'), (True, 'Resume')):
            term.set_time_controls(SimpleNamespace(paused=paused, effective_paused=paused, speed=2))
            term._pointer_targets.clear()
            term._hud_tooltips.clear()
            gpu_hud.draw_time_controls(term, term.pg.Rect(10, 10, 126, 39))
            rect, label, _ = term._hud_tooltips[0]
            self.assertEqual(label, action)
            self.assertEqual(term._hit_token(rect.center), 'UI_TIME:pause')
            # A real pause/play symbol is painted independently of font support.
            self.assertEqual(tuple(term.screen.get_at((rect.centerx + 2, rect.centery)))[:3],
                             tuple(term._theme['text'])[:3])

    def test_combat_waits_for_actions_independently_of_explicit_pause(self):
        term, sim = self.term, self.sim
        sim.combat_active = lambda: True
        driver = RealtimeSimulationDriver(sim)
        driver.resume(now=1)
        for controls, width, paused, expected in (
            (None, 146, False, 'Combat · Act'),
            (driver, 302, False, 'Combat · Act to advance'),
            (driver, 146, True, 'Combat paused'),
        ):
            with self.subTest(expected=expected):
                if paused:
                    driver.pause()
                term.set_time_controls(controls)
                term._hud_tooltips.clear()
                term._pointer_targets.clear()
                before = deepcopy(sim)
                with patch.object(gpu_hud, '_text', wraps=gpu_hud._text) as text:
                    gpu_hud.draw_hud(term, term.pg.Rect(0, 0, width, 450), sim, Vitals())
                self.assertIn(expected, [call.args[1] for call in text.call_args_list])
                self.assertLessEqual(term.small_font.size(expected)[0], width - 20)
                box, label, detail = term._hud_tooltips[-4]
                self.assertEqual(label, 'Tactics')
                self.assertIn('waits for each action', detail)
                self.assertIn('Space opens tactics', detail)
                self.assertEqual(term._hit_token(box.center), 'UI_TIME:pause')
                self.assertTrue(driver.effective_paused)
                self.assertEqual(driver.paused, paused)
                self.assertEqual(sim, before)

    def test_outdoor_empty_pack_cue_yields_to_gameplay_and_never_claims_an_action(self):
        term, sim = self.term, self.sim
        sim.entities = EntityStore()
        sim.player_id = sim.entities.spawn()
        pack = Inventory()
        sim.entities.add(sim.player_id, pack)
        sim.combat_active = lambda: False

        def labels(vitals=None, size=(302, 645)):
            term._hud_tooltips.clear()
            term._pointer_targets.clear()
            with patch.object(gpu_hud, '_text', wraps=gpu_hud._text) as text:
                gpu_hud.draw_hud(term, term.pg.Rect((0, 0), size), sim, vitals or Vitals())
            return [str(call.args[1]) for call in text.call_args_list]

        cue = 'Right-click to gather'
        first = labels()
        self.assertIn(cue, first)
        self.assertIn('Enter · Survival & work', first)
        targets = term._pointer_targets.copy()
        self.assertEqual(pack.items, {})
        pack.add('core:wood', 1)
        self.assertNotIn(cue, labels())
        self.assertEqual(targets, term._pointer_targets)
        pack.items.clear()
        self.assertNotIn(cue, labels(size=(162, 405)))
        self.assertNotIn(cue, labels(Vitals(thirst=79)))
        self.assertNotIn(cue, labels(Vitals(hp=49)))
        sim.combat_active = lambda: True
        self.assertNotIn(cue, labels())
        sim.combat_active = lambda: False
        sim.state.interior_actors = {'player': object()}
        self.assertNotIn(cue, labels())
        sim.state.interior_actors.clear()
        sim.state.prepared_meals = {'meal': object()}
        self.assertNotIn(cue, labels())

    def test_compact_footer_keeps_clickable_tabs_clear_of_section_title(self):
        term = self.term
        for tab, headline in (('activity', 'RECENT EVENTS'), ('combat', 'DAMAGE EVENTS')):
            term._world_activity_tab = tab
            for width in (432, 934):
                with patch.object(term, 'small_font', Mock(wraps=term.small_font)) as font:
                    term._draw_footer(term.pg.Rect(10, 100, width, 95), 'Testing', self.sim)
                self.assertEqual(headline in [call.args[0] for call in font.render.call_args_list], width > 500)
                targets = [(rect, token) for rect, token in term._pointer_targets if token.startswith('FOOTER_TAB:')]
                self.assertEqual([token for rect, token in targets], ['FOOTER_TAB:activity', 'FOOTER_TAB:combat'])
                for rect, token in targets:
                    self.assertEqual(term._hit_token(rect.center), token)
