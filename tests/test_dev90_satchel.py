"""The ledger counts books by weight, the player handles distinct copies."""
import os
from types import SimpleNamespace as Row
import unittest
from unittest.mock import Mock, patch
import wave

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.presentation.local_sound import ROOT
from worldseed.sim.commands import DropCommand, ReadBookCommand, StoreCommand, TakeFromContainerCommand
from worldseed.systems.reading import BOOK, TRADE
from worldseed.systems.state import BookState, ContainerState, LivingWorldState
from worldseed.ui import book_reader, volume_slots
from worldseed.ui.stock_browser import visible_stacks
from worldseed.ui.pygame_terminal import PygameTerminal


class SatchelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.bag = Inventory({BOOK: 4})
        self.store = ContainerState(uid='box', owner='player', items={BOOK: 1}, x=0, y=0, z=0, kind='chest',
                         name='Chest', condition=100, movable=False,
                         capacity_mass_g=20000, capacity_volume_ml=20000)
        self.state.containers['box'] = self.store
        for i, title in enumerate(('Reeds', 'A Salt Road', 'Reeds', 'Green Ash', 'Rivers')):
            uid = f'copy:{i}'
            self.state.books[uid] = BookState(uid, title, 'Mira', 'lesson:'+title, 0, '',
                                               'player' if i<4 else 'container:box', TRADE)
        self.execute = Mock(return_value=Row(reading_notice="Rereading"))
        entities = Row(get=lambda *_: self.bag)
        self.sim = Row(state=self.state, registry=self.reg, entities=entities, player_id=1,
                       player_pos=WorldPos(0,0), log=[], execute=self.execute,
                       property_storage=Row(blocks_actor=lambda *_:False),
                       building=Row(nearby_container=lambda _:self.store, container_load=lambda _: (600,900)))
        self.ctx = Row(sim=self.sim, registry=self.reg, player_id=1, entities=entities)

    def term(self, *keys):
        return Row(mouse_ui=True, present_feature_menu=Mock(), size=lambda:(100,34),
                   read_key=iter(keys).__next__)

    def test_distinct_equal_titles_and_load_survive_search_sort_and_first_read(self):
        def inventory():
            return app._inventory_ui_data(self.reg,self.bag,self.sim)
        before = self.state.to_dict()
        data = inventory()
        slots = data['items']
        self.assertEqual(4, len(slots))
        self.assertEqual(4, data['stack_count'])
        self.assertEqual(4, data['item_count'])
        self.assertEqual({1}, {m['count'] for m in slots.values()})
        self.assertAlmostEqual(sum(m['mass_kg'] for m in slots.values()), data['total_mass_kg'])
        self.assertAlmostEqual(sum(m['volume_l'] for m in slots.values()), data['total_volume_l'])
        found = visible_stacks(self.reg,slots,query='reeds',order='Name')
        self.assertEqual([m['book_uid'] for _,m in found],['copy:0','copy:2'])
        self.assertEqual(before,self.state.to_dict())
        from worldseed.systems.reading import text_key
        self.state.player_read_texts.append(text_key(self.state.books['copy:2']))
        after = inventory()['items']
        self.assertEqual(list(slots),list(after))
        self.assertEqual([m['read'] for m in after.values()], [True,False,True,False])

    def test_hud_opens_exact_book_then_returns_to_same_slot_without_selector(self):
        term = self.term('u','ESC')
        with patch.object(book_reader,'_pages') as pages:
            app._handle_menu(self.ctx,term,'UI_VOLUME:copy:2')
        self.execute.assert_called_once_with(ReadBookCommand(1,'','copy:2'))
        self.assertEqual(pages.call_args.args[3].uid,'copy:2')
        for frame in term.present_feature_menu.call_args_list:
            self.assertEqual(frame.args[0],'inventory_unified')
            self.assertEqual(frame.args[3],2)

    def test_selected_and_shift_transfers_keep_exact_identity(self):
        for tokens, cmd in [
            (['UI_SELECT:2','x'],DropCommand(1,BOOK,1,'copy:2')),
            (['UI_CONTEXT:1','e'],StoreCommand(1,BOOK,1,book_uid='copy:1')),
            (['UI_SHIFT_SELECT:3'],StoreCommand(1,BOOK,1,book_uid='copy:3')),
        ]:
            self.execute.reset_mock()
            app._inventory_menu(self.ctx,self.term(*tokens,'ESC'))
            self.execute.assert_called_once_with(cmd)
        self.execute.reset_mock()
        # The two panes interleave their rows. Transferring the shelf volume
        # must not take the similarly numbered row from the backpack.
        app._storage_menu(self.ctx,self.term('UI_SHIFT_SELECT:1','ESC'),'box')
        self.execute.assert_called_once_with(TakeFromContainerCommand(1,BOOK,1,'box','copy:4'))
        self.execute.reset_mock()
        app._storage_menu(self.ctx,self.term('UI_ACTION:store_many','ESC'),'box')
        self.assertEqual([c.args[0].book_uid for c in self.execute.call_args_list],
                         ['copy:0','copy:1','copy:2','copy:3'])

    def test_hud_reuses_active_set_and_detects_swapped_ownership(self):
        owner = Row()
        rows = volume_slots.hud_bindings(owner,self.state,4)
        with patch('worldseed.systems.reading.copies',side_effect=AssertionError):
            self.assertIs(rows,volume_slots.hud_bindings(owner,self.state,4))
        self.state.books['copy:0'].owner='container:box'
        self.state.books['copy:4'].owner='player'
        self.assertEqual([b.uid for b in volume_slots.hud_bindings(owner,self.state,4)],
                         ['copy:1','copy:2','copy:3','copy:4'])

    @unittest.skipUnless(PygameTerminal.available(),"requires pygame-ce")
    def test_opening_plays_only_leather_and_gear_matches_flap(self):
        with wave.open(str(ROOT/'satchel.wav')) as f:
            self.assertEqual((1,2),(f.getnchannels(),f.getsampwidth()))
            self.assertTrue(.2 < f.getnframes()/f.getframerate() < .8)
        term = PygameTerminal(1000,700)
        term.enter()
        try:
            from worldseed.ui.leatherwork import _back
            term.pg.event.clear()
            term._draw_chrome('WORLDSEED // LOCAL')
            term._local_sound = Mock()
            term.read_key = iter(('UI_REDRAW','ESC')).__next__
            app._inventory_menu(self.ctx,term)
            term._local_sound.play.assert_called_once_with('satchel',.36)
            self.assertEqual(_back(term.pg,(850,600),False).get_at((180,33)),
                             _back(term.pg,(850,600),True).get_at((180,33)))
        finally:
            term.restore()
