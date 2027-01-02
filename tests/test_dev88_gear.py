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

    def test_hands_and_feet_mirror_their_icon_and_keep_the_pack_art_intact(self):
        from worldseed.ui.gear_browser import fitting_icon
        pg = self.term.pg
        icons = self.term._visuals
        for item in self.sim.registry.items.values():
            if item.equip_slot not in ('hands','left_hand','left_foot'):
                continue
            with self.subTest(iid=item.id):
                src=pg.image.load(icons.resolve(icons.ref('items',item.id))).convert_alpha()
                before=pg.image.tobytes(src,'RGBA')
                limb='foot' if item.equip_slot=='left_foot' else 'hand'
                left,right=[fitting_icon(pg,src,item.id,side+'_'+limb) for side in ('left','right')]
                self.assertEqual(pg.image.tobytes(src,'RGBA'), before)
                self.assertEqual(pg.image.tobytes(left,'RGBA'),
                                 pg.image.tobytes(pg.transform.flip(right,True,False),'RGBA'))
                self.assertNotEqual(pg.image.tobytes(left,'RGBA'),pg.image.tobytes(right,'RGBA'))
                ratio=pg.mask.from_surface(left).count()/pg.mask.from_surface(src).count()
                if item.equip_slot=='hands':
                    self.assertTrue(0.4 < ratio < 0.6)
                else:
                    self.assertEqual(ratio,1)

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
        from tools.import_generated_item_icons import ROOT, PROVENANCE
        sources = json.loads(PROVENANCE.read_text("utf8"))
        # Retain byte-for-byte source reproduction for native kit sheets.
        gear = {}
        for name in ("pixellab_field_kit", "pixellab_freight", "pixellab_clinic"):
            kit = next(row for row in sources["sheets"] if row["id"] == name)
            with Image.open(ROOT/kit["source"]) as sheet:
                for index, iid in enumerate(kit["item_ids"]):
                    self.assertNotIn(iid, gear)
                    x,y = index % kit["columns"] * 64, index // kit["columns"] * 64
                    gear[iid] = sheet.crop((x,y,x+64,y+64))
        # The three standalone smith icons were authored at native size.
        # Their original RGBA digests are pinned in the source manifest.
        from hashlib import sha256
        smithy = {row["item_id"]:row["rgba_sha256"] for row in sources["items"]
                  if row["sheet_id"] in {"smithy_armor_hammer", "smithy_smith_hammer", "smithy_smith_tongs"}}
        self.assertEqual(len(smithy), 3)
        works = set()
        for row in json.loads(ITEMS.read_text('utf8')):
            if not selected(row):
                continue
            with self.subTest(item=row['id']), Image.open(SPRITES/(row['asset']+'.png')) as icon:
                self.assertEqual(icon.size, (64, 64))
                self.assertEqual(icon.mode, 'RGBA')
                if row["id"] in smithy:
                    self.assertEqual(sha256(icon.tobytes()).hexdigest(), smithy[row["id"]])
                else:
                    expected = gear[row['id']] if row['id'] in gear else draw(row)
                    self.assertEqual(icon.tobytes(), expected.tobytes())
                works.add(icon.tobytes())
        self.assertGreaterEqual(len(works), 175)


@unittest.skipUnless(PygameTerminal.available(), "requires pygame-ce")
class FreightPointer(unittest.TestCase):
    def test_both_hands_use_one_load_and_right_click_opens_placement(self):
        from worldseed.ui.field_controls import _equipment
        from worldseed.ui.cargo_menu import placement, execute
        from worldseed.ui.cargo_view import draw, ghost
        from worldseed.systems.cargo_state import Cargo, ground
        from worldseed.sim.commands import CargoCommand
        from tests.test_blood_cargo import HandTests
        case = HandTests()
        self.addCleanup(case.doCleanups)
        sim = case.make()
        p = sim.player_pos
        sim.state.cargo["load"] = Cargo("load","crate","player")
        ctx = SimpleNamespace(sim=sim,player_id=sim.player_id)
        term = PygameTerminal(960,720)
        term.enter()
        self.addCleanup(term.restore)
        pg = term.pg
        term._input_mode = "world"
        term._field_regions = []
        term._hud_tooltips = []
        term._pointer_targets = []
        term.display_options["hotbar_visible"] = True
        before = sim.state.to_dict()
        _equipment(term,sim,None)
        targets = {key:rect for rect,key in term._pointer_targets}
        pg.event.clear()
        for hand in ("R","L"):
            rect = targets["UI_HAND:"+hand]
            self.assertEqual(term._hit_token(rect.center),"UI_HAND:"+hand)
            pg.event.post(pg.event.Event(pg.MOUSEBUTTONDOWN,button=3,pos=rect.center))
            pg.event.post(pg.event.Event(pg.KEYDOWN,key=pg.K_ESCAPE,unicode="",mod=0))
            self.assertEqual(term.read_key(),"UI_HAND_PLACE")
            pg.event.clear()
        placement(ctx,term)
        view = dict(sim=sim,tile_px=44,grid_x=200,grid_y=260,left=p.x,top=p.y,
                    visible=sim.visible_tiles_set,used=term.screen.get_rect())
        msg,_ = ghost(term,view,term._homestead_placement,(p.x,p.y))
        self.assertEqual(msg,"Place load here")
        self.assertEqual(sim.state.to_dict(),before)
        execute(ctx,term,CargoCommand(sim.player_id,"drop","load",x=p.x,y=p.y))
        self.assertIsNone(term._homestead_placement)
        self.assertEqual(sim.state.cargo["load"].holder,ground(p))
        self.assertEqual(term._cargo_landing[1],"crate")
        draw(term,view)
