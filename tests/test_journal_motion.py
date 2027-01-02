"""Exercise actual pointer and keyboard events between page-turn frames."""
import os
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.ui import attribute_sheet, lore_journal, skill_journal
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.session import NavigationStack, RouteState


@unittest.skipUnless(PygameTerminal.available(), "pygame-ce optional")
class JournalMotionTests(unittest.TestCase):
    def setUp(self):
        self.sim, _ = prepared_engine(self)
        self.enterContext(patch.dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy"))
        self.term = PygameTerminal(1100, 720)
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.term._reduced_motion = False

    def exercise(self, show, actions):
        t, pg = self.term, self.term.pg
        read = t.read_key
        nav = NavigationStack(RouteState("world", "World"))
        frames, events = {}, iter(actions)
        action = None
        before = self.sim.state.to_dict()

        def drive():
            nonlocal action
            pg.event.clear()
            if getattr(t, "_folio_next_frame", 0):
                # Sample a strip across the open book before the next real redraw.
                area = t._live_bounds.copy()
                area.y += area.h // 2
                area.h = 30
                frames[action].add(pg.image.tobytes(t.screen.subsurface(area), "RGB"))
                token = read()
                self.assertEqual(token, "UI_REDRAW")
                return token
            action = next(events)
            frames[action] = set()
            if action.startswith("BOOK:"):
                hit = next(rect for rect, target in t._pointer_targets if target == action)
                pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=hit.center))
            else:
                key = {"PGDN": pg.K_PAGEDOWN, "DOWN": pg.K_DOWN, "ESC": pg.K_ESCAPE}[action]
                pg.event.post(pg.event.Event(pg.KEYDOWN, key=key, unicode=""))
            token = read()
            self.assertEqual(token, action)
            return token

        with patch.object(t, "read_key", side_effect=drive):
            show(t, self.sim, nav)
        self.assertEqual(nav.depth, 1)
        self.assertEqual(self.sim.state.to_dict(), before)
        self.assertFalse(t._folio_next_frame)
        self.assertIsNone(next(events, None))
        for action in actions[:-1]:
            if t._reduced_motion:
                self.assertFalse(frames[action])
            else:
                self.assertGreaterEqual(len(frames[action]), 3, action)

    def test_lore_tabs_report_and_back(self):
        self.exercise(lore_journal.open_journal, ["BOOK:tab:Magic", "BOOK:report", "BOOK:return", "ESC"])

    def test_skill_tab_boundary_chapter_and_attributes(self):
        self.exercise(skill_journal.show, ["PGDN", "BOOK:row:0", "BOOK:tab:Attributes", "DOWN", "BOOK:close"])

    def test_reduced_motion_still_navigates(self):
        self.term._reduced_motion = True
        self.exercise(attribute_sheet.show, ["DOWN", "BOOK:tab:Combat", "BOOK:close"])
