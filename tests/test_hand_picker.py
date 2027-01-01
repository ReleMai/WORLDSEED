"""Exercise the pack and Main hand routes with real pointer targets."""
from copy import deepcopy
import os
from unittest import TestCase

os.environ.setdefault('SDL_VIDEODRIVER','dummy')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.sim.commands import ReadyWeaponCommand
from worldseed.systems.gear_appearance import UNMARKED, piece_for
from worldseed.ui.character_sheet import character_panel
from worldseed.ui.hand_picker import choose_hand, stack_rows
from worldseed.ui.pygame_terminal import PygameTerminal


class Pickers(TestCase):
    def setUp(self):
        sim, db = prepared_engine(self)
        sim._ensure_nearby_world = lambda *a,**kw: None
        self.ctx = app.GameContext(db,sim.registry,sim.world,sim.entities,sim,1)
        self.bag = sim.entities.get(1,Inventory)
        self.bag.items.clear()
        self.sim = sim
        self.term = PygameTerminal(640,480)
        self.term.enter()
        self.addCleanup(self.term.restore)

    def setup_stack(self, iid, count=2):
        self.bag.add(iid,count)
        return [self.sim.artifacts.create(iid,'smith',n,95-n*7,'core:copper',origin='craft')
                for n in range(count)]

    def click_sequence(self, *actions):
        steps = iter(actions)
        def read():
            value = next(steps)
            if not value.startswith('UI_ACTION:'):
                return value
            targets = self.term._pointer_targets
            matches = [r for r,token in targets if token==value]
            self.assertTrue(matches,(value,[token for r,token in targets]))
            self.assertTrue(self.term.screen.get_rect().contains(matches[0]))
            self.assertEqual(self.term._hit_token(matches[0].center),value)
            return value
        self.term.read_key = read

    def test_pack_click_with_reference_change_and_same_material_rolls(self):
        iid = 'core:iron_sword'
        self.setup_stack(iid,7)
        rows = stack_rows(self.sim,iid)
        self.assertGreater(rows[0]['stats']['Damage'],rows[-1]['stats']['Damage'])
        self.click_sequence('UI_ACTION:use','UI_ACTION:focus:1','UI_ACTION:pin','END',
                            'UI_ACTION:equip','ESC')
        app._inventory_menu(self.ctx,self.term)
        self.assertEqual(self.sim.state.player_hand_artifact,rows[-1]['uid'])
        self.assertEqual(self.bag.count(iid),7)
        meta = app._inventory_ui_data(self.sim.registry,self.bag,self.sim)['items'][iid]
        self.assertEqual(meta['quality'],rows[-1]['stats']['Quality'])

    def test_main_hand_can_select_a_tool_or_a_plain_copy(self):
        iid = 'core:felling_axe'
        self.setup_stack(iid)
        self.bag.add(iid,1)
        rows = stack_rows(self.sim,iid)
        self.assertEqual(rows[-1]['uid'],UNMARKED)
        self.assertNotEqual(rows[0]['stats']['Tool power'],rows[1]['stats']['Tool power'])
        self.click_sequence('UI_ACTION:slot:hand','UI_ACTION:fit','DOWN','UI_ACTION:equip','ESC')
        character_panel(self.ctx,self.term,'Gear')
        self.assertEqual(piece_for(self.sim.state,iid).uid,rows[1]['uid'])
        self.click_sequence('END','\r')
        self.assertEqual(choose_hand(self.sim,self.term,iid),ReadyWeaponCommand(1,iid,UNMARKED))

    def test_comparing_and_cancelling_never_takes_a_turn_or_changes_gear(self):
        iid = 'core:iron_sword'
        first,other = self.setup_stack(iid)
        self.sim.execute(ReadyWeaponCommand(1,iid,first.uid))
        other.condition = 0
        original = deepcopy(self.sim.state.to_dict()),self.sim.turn
        self.click_sequence('END','\r','HOME','ESC')
        self.assertIsNone(choose_hand(self.sim,self.term,iid))
        self.assertEqual(original,(self.sim.state.to_dict(),self.sim.turn))
