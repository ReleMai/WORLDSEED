"""Field kit controls, static redraws and anatomical injury marks."""
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory, Vitals
from worldseed.systems.state import LivingWorldState
from worldseed.ui.body_chart import illustration
from worldseed.ui.character_sheet import _show
from worldseed.ui.pygame_terminal import PygameTerminal


@unittest.skipUnless(PygameTerminal.available(), "requires pygame-ce")
class FieldKit(unittest.TestCase):
    def setUp(self):
        self.term = PygameTerminal(960, 720)
        self.term.enter()
        self.addCleanup(self.term.restore)
        self.term.read_key = lambda: 'ESC'
        self.state = LivingWorldState()
        self.state.player_wounds = [dict(part='head', severity=59, age_hours=4, type='crush')]
        self.state.player_body_parts['head'] = 83
        bag = Inventory({'core:iron_helmet': 1})
        entities = SimpleNamespace(get=lambda pid, cls: bag if cls is Inventory else Vitals())
        self.sim = SimpleNamespace(state=self.state, registry=ContentRegistry.load(DATA_DIR),
                                   entities=entities, player_id=1)

    @patch('worldseed.ui.pygame_terminal.draw_floating_panel_frame', side_effect=AssertionError)
    def test_unframed_windows_keep_controls_and_leave_state_unchanged(self, _):
        t = self.term
        before = self.state.to_dict()
        for size in ((960, 720), (800, 520)):
            t._resize(*size)
            for packed in (False, True):
                _show(t, self.sim, 'Gear', 'head', '', 0, '', packed)
                tokens = dict((token, r) for r, token in t._pointer_targets)
                for token in ('UI_ACTION:fit', 'UI_ACTION:slot:left_hand', 'UI_ACTION:close_pack' if packed else 'ESC'):
                    self.assertEqual(t._hit_token(tokens[token].center), token)
                self.assertEqual('UI_ACTION:back' in tokens, packed)
                from worldseed.systems.gear_slots import SLOTS
                self.assertEqual({k for k in tokens if k.startswith('UI_ACTION:slot:')},
                                 {'UI_ACTION:slot:'+key for key in SLOTS})
            from worldseed.ui.book_spread import open_spread
            spread, _, _ = open_spread(t)
            self.assertEqual([key for _, key in t._pointer_targets], ['ESC'])
            self.assertTrue(spread.contains(t._pointer_targets[0][0]))
        self.assertEqual(before, self.state.to_dict())

    def test_gear_redraw_reuses_plate_and_observes_live_changes(self):
        def draw():
            _show(self.term, self.sim, 'Gear', 'head', '', 0, '', True)
            return self.term._fitted_image
        idle = draw()
        for _ in range(12):
            self.assertIs(draw(), idle)
        self.state.player_wounds[0]['bandaged'] = True
        dressed = draw()
        self.assertIsNot(dressed, idle)
        self.state.player_equipment['head'] = 'core:iron_helmet'
        fitted = draw()
        self.assertIsNot(dressed, fitted)
        self.state.player_readied_weapon = 'core:iron_sword'
        self.assertIsNot(fitted, draw())

    def test_bruise_follows_head_and_treatment_not_bone_diagram(self):
        pg = self.term.pg
        def pixels(internal=False):
            return pg.image.tobytes(illustration(pg, self.state, internal), 'RGBA')
        healthy = LivingWorldState()
        bruise = pixels()
        self.assertNotEqual(bruise, pg.image.tobytes(illustration(pg, healthy, False), 'RGBA'))
        bone = pixels(True)
        self.assertEqual(bone, pg.image.tobytes(illustration(pg, healthy, True), 'RGBA'))
        self.state.player_wounds[0]['bandaged'] = True
        self.assertNotEqual(bruise, pixels())
        self.state.player_wounds[0]['fracture'] = True
        self.assertNotEqual(bone, pixels(True))


class AuthoredArtwork(unittest.TestCase):
    def test_equipment_matches_native_exports(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('Pillow is a build dependency')
        from tools.draw_field_gear import ITEMS, SPRITES, selected, draw
        from tools.import_generated_item_icons import ROOT, PROVENANCE, isolate_source, extract_icon
        sources = json.loads(PROVENANCE.read_text("utf8"))
        kit = next(row for row in sources["sheets"] if row["id"]=="dev95_frontier_kit")
        # Frontier uniforms and weapons are authored on an atlas. Check the actual
        # source pixels for every one, preserving native checks on the old gear.
        with Image.open(ROOT/kit["source"]) as sheet, Image.open(ROOT/kit["ownership_map"]) as mask:
            gear = {}
            for index, iid in enumerate(kit["item_ids"],1):
                source, bounds = isolate_source(sheet, mask, index)
                gear[iid] = extract_icon(source, bounds)[0]
        works = set()
        for row in json.loads(ITEMS.read_text('utf8')):
            if not selected(row):
                continue
            with self.subTest(item=row['id']), Image.open(SPRITES/(row['asset']+'.png')) as icon:
                self.assertEqual(icon.size, (64, 64))
                self.assertEqual(icon.mode, 'RGBA')
                expected = gear[row['id']] if row['id'] in gear else draw(row)
                self.assertEqual(icon.tobytes(), expected.tobytes())
                works.add(icon.tobytes())
        self.assertGreaterEqual(len(works), 147)
