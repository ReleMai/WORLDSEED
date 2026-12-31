"""Graphical care targets resolve the displayed wound against the live pack."""
import os
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.systems.state import InfectionState
from worldseed.ui.body_chart import draw_chart
from worldseed.ui.character_sheet import _show, character_panel
from worldseed.ui.health_chart import care_options
from worldseed.ui.health_pages import TABS
from worldseed.ui.pygame_terminal import PygameTerminal


@unittest.skipUnless(PygameTerminal.available(), 'requires pygame-ce')
class HealthPanel(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.state = self.sim.state
        self.inv = self.sim.entities.get(self.sim.player_id, Inventory)
        for item in ('core:bandage', 'core:soap', 'core:splint'):
            self.inv.remove(item, self.inv.count(item))
        self.wound = dict(part='right_arm', type='cut', severity=27, tissue='skin')
        self.state.player_wounds = [self.wound]
        self.t = PygameTerminal(800, 520)
        self.t.enter()
        self.addCleanup(self.t.restore)
        self.t.pg.event.clear()

    def drive(self, *actions):
        t = self.t
        pg = t.pg
        events = iter(actions)
        read = t.read_key

        def key():
            event = next(events)
            if callable(event):
                event = event()
            if isinstance(event, int):
                pg.event.post(pg.event.Event(pg.KEYDOWN, key=event, unicode='', mod=0))
            else:
                button, token = event
                targets = [box for box, hit in t._pointer_targets if hit == 'UI_ACTION:' + token]
                self.assertTrue(targets, token)
                box = targets[0]
                self.assertEqual(t._hit_token(box.center), 'UI_ACTION:' + token)
                pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=button, pos=box.center))
            return read()

        with patch.object(t, 'read_key', key):
            character_panel(SimpleNamespace(sim=self.sim), t, 'Anatomy')
        self.assertIsNone(next(events, None))

    def test_cut_without_supplies_shows_no_actions_and_escape_preserves_parent(self):
        before = deepcopy(self.state.to_dict())
        esc = self.t.pg.K_ESCAPE
        with patch.object(self.t, '_paint_action_popup', wraps=self.t._paint_action_popup) as popup:
            self.drive((1, 'part:right_arm'), (3, 'inspect:focus'), esc, esc, esc)
            self.assertEqual(popup.call_args.kwargs['subtitle'], 'No viable actions')
            self.assertEqual(popup.call_args.args[3], [('Back', 'ESC')])
        self.assertEqual(self.state.to_dict(), before)

    def test_direct_marker_picks_exact_cut_and_consumes_one_bandage(self):
        other = dict(self.wound, severity=48, bleeding=2)
        self.state.player_wounds.insert(0, other)
        self.inv.add('core:bandage', 2)
        with patch.object(self.t, '_paint_action_popup', wraps=self.t._paint_action_popup) as popup:
            esc = self.t.pg.K_ESCAPE
            self.drive((1, 'mark:right_arm:1'), (3, 'mark:right_arm:1'),
                       (1, 'care:core:bandage'), esc, esc)
            self.assertIn('Bandage wound', popup.call_args.args[3][0][0])
        self.assertTrue(self.wound['bandaged'])
        self.assertFalse(other.get('bandaged'))
        self.assertEqual(self.inv.count('core:bandage'), 1)
        self.assertEqual(care_options(self.sim, self.wound), {})

    def test_keyboard_can_inspect_and_cancel_without_using_supplies(self):
        self.inv.add('core:bandage', 1)
        before = deepcopy(self.state.to_dict())
        pg = self.t.pg
        self.drive(pg.K_RETURN, pg.K_DOWN, pg.K_RETURN, pg.K_ESCAPE)
        self.assertEqual(self.state.to_dict(), before)
        self.assertEqual(self.inv.count('core:bandage'), 1)

    def test_stale_popup_handles_removal_and_replacement_without_treating_another_injury(self):
        self.inv.add('core:bandage', 1)
        start = self.sim.clock.minute

        def replace():
            self.state.player_wounds[:] = [dict(self.wound)]
            return 1, 'care:core:bandage'

        def withdraw():
            self.inv.remove('core:bandage', 1)
            return 1, 'care:core:bandage'

        esc = self.t.pg.K_ESCAPE
        self.drive((3, 'part:right_arm'), replace, esc)
        self.assertEqual(self.inv.count('core:bandage'), 1)
        self.drive((3, 'part:right_arm'), withdraw, esc)
        self.assertEqual(self.state.player_wounds, [self.wound])
        self.assertFalse(self.wound.get('bandaged'))
        self.assertEqual(self.sim.clock.minute, start)

    def test_injury_paging_preserves_choice_after_escape_and_handles_reordering(self):
        records = [dict(self.wound, severity=40-i) for i in range(6)]
        self.state.player_wounds = records
        target = records[4]
        self.inv.add('core:soap', 1)
        self.inv.add('core:splint', 1)
        self.assertEqual(set(care_options(self.sim, target)), {'core:soap'})
        esc = self.t.pg.K_ESCAPE

        def reorder():
            records.reverse()
            return 1, 'care:core:soap'

        self.drive((1, 'part:right_arm'), *[(1, 'next')]*4, (3, 'inspect:focus'),
                   esc, (3, 'inspect:focus'), reorder, esc, esc)
        self.assertTrue(target.get('cleaned'))
        self.assertEqual([w for w in records if w.get('cleaned')], [target])
        self.assertEqual(self.inv.count('core:soap'), 0)

    def test_internal_fracture_offers_splint_and_keeps_skin_wound_separate(self):
        fracture = dict(part='right_arm', type='impact', severity=37, tissue='bone', fracture=True)
        self.state.player_wounds.append(fracture)
        for item in ('core:soap', 'core:bandage', 'core:splint'):
            self.inv.add(item, 1)
        self.assertEqual(set(care_options(self.sim, fracture)), {'core:splint'})
        self.drive((1, 'sheet:Internal'), (3, 'part:right_arm'),
                   (1, 'care:core:splint'), self.t.pg.K_ESCAPE)
        self.assertTrue(fracture['splinted'])
        self.assertEqual(self.inv.count('core:splint'), 0)
        self.assertEqual(self.inv.count('core:bandage'), 1)
        self.assertEqual(self.inv.count('core:soap'), 1)

    def test_no_wound_hover_keeps_the_same_plate_outside_the_highlight(self):
        self.state.player_wounds.clear()
        t = self.t
        area = t.pg.Rect(10,10,244,390)

        def draw():
            t._pointer_targets.clear()
            draw_chart(t, area, self.state, False, '')
            legs = area.copy()
            legs.top += 240
            legs.height = 150
            return t.pg.image.tobytes(t.screen.subsurface(legs), 'RGB')

        t._last_mouse = (0,0)
        initial = draw()
        t._last_mouse = next(box.center for box,k in t._pointer_targets if k=='UI_ACTION:part:head')
        self.assertEqual(draw(), initial)

    def test_all_pages_are_observational_and_fit_small_and_full_windows(self):
        t = self.t
        uid = next(iter(self.sim.registry.diseases))
        for key in ('a', 'b'):
            self.state.infections[key] = InfectionState(key, uid, 'player', 'player', 0, stage='symptomatic')
            self.state.player_infections.append(key)
        before = deepcopy(self.state.to_dict())
        with patch.object(t, 'read_key', return_value='ESC'):
            for size in ((640,480), (1920,1080)):
                t._resize(*size)
                for tab in TABS:
                    _show(t,self.sim,tab,'','',1,'',False)
                    tokens = {token for _,token in t._pointer_targets}
                    self.assertFalse({'UI_ACTION:medicine', 'UI_ACTION:overview'} & tokens)
                    self.assertTrue({'UI_ACTION:sheet:'+name for name in TABS} <= tokens)
                    if tab == 'Recovery':
                        self.assertIn('UI_ACTION:next', tokens)
                    for box, token in t._pointer_targets:
                        self.assertTrue(t.screen.get_rect().contains(box), (tab,box,token))
        self.assertEqual(self.state.to_dict(), before)
