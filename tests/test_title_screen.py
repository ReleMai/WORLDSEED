"""Graphical startup under the real pygame event adapter, without user saves."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from worldseed.ui import startup, startup_options
from worldseed.ui.new_world import Draft, POOLS, PRESETS, preset_build
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.title_screen import TitleScreen


class StartingBuilds(unittest.TestCase):
    def test_name_pools_have_hundreds_of_choices_and_cannot_repeat_the_current_name(self):
        from worldseed.ui import creation_names as names
        from worldseed.ui.new_world import FIELDS
        for field,first,last,join in (
                ('world', names.WORLD_ROOTS, names.WORLD_ENDINGS, ''),
                ('player', names.GIVEN_NAMES, names.FAMILY_NAMES, ' ')):
            combinations = {a+join+b for a in first for b in last if a.lower()!=b.lower()}
            self.assertGreaterEqual(len(combinations),1000)
            self.assertLessEqual(max(map(len,combinations)), FIELDS[field])
            with patch.object(names.secrets,'choice',side_effect=lambda options:options[0]):
                initial = names.suggestion(field)
                following = names.suggestion(field, initial)
                self.assertNotEqual(initial, following)
                self.assertIn(following, combinations)

    def test_profession_survives_seed_changes_and_only_applies_to_workshop(self):
        from worldseed.systems.workshop_start import TRADES, trade_for
        draft = Draft(origin='workshop')
        for trade in TRADES:
            draft.cycle('profession',1,trade.name)
            for seed in ('wheat', 'mint', 'oak'):
                draft.seed = seed
                self.assertEqual(draft.trade,trade)
                self.assertEqual(draft.selection().profession,trade.name)
        draft.cycle('origin',1,'village')
        self.assertIsNone(draft.selection().profession)
        with self.assertRaises(ValueError):
            trade_for(b'copper','unknown')

    def test_each_build_spends_the_existing_budgets_and_can_be_rebalanced(self):
        for name in PRESETS:
            with self.subTest(name=name):
                draft = Draft(build=preset_build(name))
                for pool, (definitions, budget, floor, cap) in POOLS.items():
                    self.assertEqual(0, draft.left(pool))
                    values = draft.build[pool]
                    if pool != 'talents':
                        self.assertEqual({row[0] for row in definitions}, set(values))
                        self.assertTrue(all(floor <= value <= cap for value in values.values()))
                self.assertFalse(draft.adjust('attributes', 'endurance', -1))
                self.assertEqual(1, draft.left('attributes'))
                self.assertFalse(draft.adjust('attributes', 'agility', 1))
                self.assertEqual(0, draft.left('attributes'))
                self.assertTrue(draft.adjust('skills', 'fishing', 1))
                self.assertEqual(0, draft.left('skills'))


@unittest.skipUnless(PygameTerminal.available(), 'pygame-ce required')
class StartupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for context in (patch.dict(os.environ, {'SDL_VIDEODRIVER':'dummy','SDL_AUDIODRIVER':'dummy'}),
                        patch.object(startup, 'DEFAULT_SAVE_DIR', self.root),
                        patch.object(startup_options, 'OPTIONS_PATH', self.root / 'display.json')):
            context.start()
            self.addCleanup(context.stop)
        self.term = PygameTerminal(800, 520)
        self.term.enter()
        self.addCleanup(self.term.restore)

    def test_world_draft_edits_keep_case_seed_budget_and_selection(self):
        original = self.root / 'Ash.db'
        original.write_bytes(b'untouched')
        menu = TitleScreen(self.term, [])
        keys = ['\r', '\r', *'Ash', 'UI_SELECT:1', *'SeedWASD', '\r', 'DOWN', 'RIGHT', '\t',
                '\r', *'Sada', '\r', 'DOWN', 'RIGHT', 'UI_ACTION:adjust:2:umber',
                'UI_ACTION:adjust:3:braid', 'UI_ACTION:adjust:6:teal', '\t',
                'DOWN', '\r', 'LEFT', 'ESC', '\t', '\r', 'DOWN', 'RIGHT', 'ESC',
                '\t', 'ESC', '\t', '\t']
        with patch.object(self.term, 'read_key', side_effect=keys):
            result = menu.run()
        self.assertEqual(result.player_name, 'Sada')
        self.assertEqual(result.origin, 'village')
        self.assertEqual(result.world_name, 'Ash')
        self.assertEqual(result.seed_hex, b'SeedWASD'.hex())
        self.assertEqual(result.player_sex, 'female')
        self.assertEqual(result.player_appearance['tunic'], 'teal')
        self.assertEqual(result.player_appearance['hair'], 'braid')
        self.assertEqual(result.player_appearance['skin'], 'umber')
        self.assertEqual(result.build['attributes']['strength'], 6)
        self.assertEqual(result.build['attributes']['agility'], 9)
        self.assertNotEqual(result.path, original)
        self.assertEqual(list(self.root.iterdir()), [original])
        self.assertEqual(original.read_bytes(), b'untouched')

    def test_narrow_buttons_roll_only_the_target_and_keep_every_cosmetic(self):
        self.term.screen = self.term.pg.Surface((640,480))
        menu = TitleScreen(self.term,[])
        draft = Draft(seed='oak')
        tokens = iter(['UI_SELECT:0','UI_ACTION:name','UI_ACTION:adjust:2:workshop',
                       'UI_ACTION:adjust:3:1','UI_ACTION:next','UI_ACTION:name',
                       'UI_ACTION:adjust:7:1','UI_ACTION:adjust:8:1',
                       'UI_ACTION:next','UI_ACTION:next','UI_ACTION:next'])
        read = self.term.read_key
        def click():
            token = next(tokens)
            for rect, _ in self.term._pointer_targets:
                self.assertTrue(self.term.screen.get_rect().contains(rect))
            box = next(r for r,t in self.term._pointer_targets if t == token)
            pg = self.term.pg
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,button=1,pos=box.center))
            return read()
        self.term.pg.event.clear()
        with patch.object(self.term,'read_key',side_effect=click), patch(
                'worldseed.ui.title_screen.Draft',return_value=draft):
            result = menu.run()
        self.assertEqual(result.seed_hex,b'oak'.hex())
        self.assertNotEqual(result.world_name,'New World')
        self.assertNotEqual(result.player_name,'Wanderer')
        self.assertEqual(result.profession,'Fisherman')
        self.assertEqual(result.player_appearance['facial_hair'],'stubble')
        self.assertEqual(result.player_appearance['scar'],'brow')
        self.assertEqual(result.player_appearance['clothes'],'work_apron')
        self.assertEqual(list(self.root.iterdir()),[])

    def test_idle_landscape_changes_only_pixels_and_obeys_reduced_motion(self):
        menu = TitleScreen(self.term, [])
        rows = [row for row, value in menu.rows()]
        self.term._reduced_motion = False
        now = self.term.pg.time.get_ticks()
        with patch.object(self.term.pg.time, 'get_ticks', side_effect=[now, now + 1000]):
            menu.present_feature_menu('title', 'Worldseed', rows, 0, page_start=0, total=len(rows))
            before = self.term.pg.image.tobytes(self.term.screen, 'RGB')
            menu.animate(now + 1000)
        self.assertNotEqual(before, self.term.pg.image.tobytes(self.term.screen, 'RGB'))
        self.assertEqual(menu.nav.snapshot(), (('home', 0, 0),))
        self.assertIsNone(menu.draft)
        self.term._reduced_motion = True
        menu.animate(now + 2000)
        self.assertEqual(menu.art.last_frame, now + 1000)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_load_progress_reuses_art_and_releases_it_after_the_last_frame(self):
        self.term.screen = self.term.pg.Surface((640, 480))
        self.term.present_loading('Opening persistent world', 0, subtitle='LOADING WORLD')
        art = self.term._loading_art
        self.term.present_loading('Loading watershed plan', .5, 'Many chunks ' * 16, subtitle='LOADING WORLD')
        self.assertIs(self.term._loading_art, art)
        self.term.present_loading('Ready', 1, subtitle='LOADING WORLD')
        self.assertIsNone(self.term._loading_art)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_narrow_paging_damaged_selection_and_continue(self):
        self.term.screen = self.term.pg.Surface((640, 480))
        saves = [startup.SaveSummary(self.root/f'{i}.db', 'A'*40, 'Mara', 'village',
                                     10, 10, 10, 'v1', i != 8) for i in range(21)]
        menu = TitleScreen(self.term, saves)
        keys = iter(['DOWN', 'DOWN', '\r', 'PGDN', '\r', 'DOWN', '\r'])
        def key():
            for rect, _ in self.term._pointer_targets:
                self.assertTrue(self.term.screen.get_rect().contains(rect))
            return next(keys)
        with patch.object(self.term, 'read_key', side_effect=key):
            self.assertEqual(menu.run().path, saves[9].path)
        self.assertEqual(menu.nav.snapshot(), (('home', 2, 0), ('load', 9, 8)))
        with patch.object(self.term, 'read_key', return_value='\r'):
            self.assertEqual(TitleScreen(self.term, saves).run().path, saves[0].path)

    def test_options_apply_on_direct_launch_and_bad_preferences_do_not_block_startup(self):
        sound = SimpleNamespace(gain=.55, enabled=True)
        self.term._local_sound = sound
        startup_options.OPTIONS_PATH.write_text('{', encoding='utf-8')
        startup_options.load_options(self.term)
        for key in ('zoom', 'motion', 'tooltips', 'volume'):
            self.assertEqual('', startup_options.change_option(self.term, key, 1))
        sound.gain = .8
        self.term._reduced_motion = False
        self.term._tile_px = 28
        startup_options.load_options(self.term)
        self.assertEqual(self.term._tile_px, 32)
        self.assertTrue(self.term._reduced_motion)
        self.assertFalse(self.term.display_options['tooltips'])
        self.assertEqual(sound.gain, .6)

    def test_pointer_swatches_use_drawn_hit_boxes_and_encode_exact_selection(self):
        menu = TitleScreen(self.term, [])
        tokens = iter(('UI_SELECT:0', 'UI_ACTION:next', 'UI_ACTION:adjust:5:jade',
                       'UI_ACTION:next', 'UI_ACTION:next', 'UI_ACTION:next'))
        read = self.term.read_key
        def click():
            pg = self.term.pg
            token = next(tokens)
            rect = next(rect for rect, item in self.term._pointer_targets if item == token)
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN, button=1, pos=rect.center))
            return read()
        self.term.pg.event.clear()
        with patch.object(self.term, 'read_key', side_effect=click):
            result = menu.run()
        self.assertEqual(result.player_appearance['eyes'], 'jade')
        self.assertEqual(list(self.root.iterdir()), [])
