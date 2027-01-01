"""Real inventory commands and mouse-driven Gear, Health and backpack windows."""
import os
from types import SimpleNamespace
import unittest

os.environ.setdefault('SDL_VIDEODRIVER','dummy')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import EquipCommand, UnequipCommand
from worldseed.systems import trauma
from worldseed.systems.state import LivingWorldState
from worldseed.ui.body_chart import ZONES, injury_flags
from worldseed.ui.character_sheet import character_panel
from worldseed.ui.gear_browser import SIDES, choices
from worldseed.ui.health_chart import resolve_care
from worldseed.ui.pygame_terminal import PygameTerminal


class Fittings(unittest.TestCase):
    def setUp(self):
        self.sim,_=prepared_engine(self)
        self.pid=self.sim.player_id
        self.state=self.sim.state
        self.inv=self.sim.entities.get(self.pid,Inventory)
        self.ctx=SimpleNamespace(sim=self.sim,registry=self.sim.registry,entities=self.sim.entities,player_id=self.pid)

    def test_side_protection_and_displaced_pairs_are_physical(self):
        self.inv.add('core:leather_glove',2)
        self.inv.add('core:leather_bracers',1)
        self.sim.execute(EquipCommand(self.pid,'core:leather_glove','right_hand'))
        self.assertGreater(self.sim.combat._player_armor('right_hand')[0],0)
        self.assertEqual(self.sim.combat._player_armor('left_hand')[0],0)
        self.assertEqual(self.sim.combat._player_armor('right_arm')[0],0)
        self.sim.execute(EquipCommand(self.pid,'core:leather_glove'))
        self.assertEqual(self.inv.count('core:leather_glove'),0)
        self.sim.execute(EquipCommand(self.pid,'core:leather_bracers','left_hand'))
        self.assertEqual(self.inv.count('core:leather_glove'),2)
        self.assertEqual(self.state.player_equipment,{'hands':'core:leather_bracers'})
        self.sim.execute(EquipCommand(self.pid,'core:leather_glove','left_hand'))
        self.assertEqual(self.inv.count('core:leather_bracers'),1)
        self.assertEqual(self.state.player_equipment,{'left_hand':'core:leather_glove'})
        self.sim.execute(EquipCommand(self.pid,'core:leather_glove','right_ring'))
        self.assertNotIn('right_ring',self.state.player_equipment)
        self.assertEqual(self.inv.count('core:leather_glove'),1)

    def test_all_slots_have_items_and_existing_save_shape_roundtrips(self):
        for item in self.sim.registry.items.values():
            if item.equip_slot or item.weapon_damage:self.inv.add(item.id,1)
        for side in SIDES:
            for key in side:self.assertTrue(choices(self.sim,key),key)
        for iid in ('bone_ring','copper_hoops','bead_necklace'):
            self.sim.execute(EquipCommand(self.pid,'core:'+iid))
            self.assertEqual(self.inv.count('core:'+iid),0)
        self.inv.add('core:bone_ring',1)
        self.sim.execute(EquipCommand(self.pid,'core:bone_ring'))
        raw=self.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).player_equipment,self.state.player_equipment)
        self.assertNotIn('overlapping paired equipment',validate_sim_state(raw))
        raw['player_equipment'].update(legs='core:leather_leggings',left_leg='core:shin_guard')
        self.assertIn('overlapping paired equipment',validate_sim_state(raw))
        self.sim.execute(UnequipCommand(self.pid,'right_ring'))
        self.assertEqual(self.state.player_equipment['left_ring'],'core:bone_ring')
        self.assertEqual(self.inv.count('core:bone_ring'),1)

    def test_injury_layer_and_stale_treatment(self):
        self.assertEqual(set(ZONES),set(trauma.REGIONS))
        w=dict(part='neck',type='cut',bleeding=5)
        self.state.player_wounds=[w]
        self.assertIn('neck',injury_flags([w],False))
        self.assertNotIn('neck',injury_flags([w],True))
        w['fracture']=True
        self.assertIn('neck',injury_flags([w],True))
        self.assertEqual(resolve_care(self.sim,w,'core:splint').wound_index,0)
        self.state.player_wounds[0]=dict(w)
        self.assertIsNone(resolve_care(self.sim,w,'core:splint'))

    def inputs(self,sequence):
        t=PygameTerminal()
        t.enter()
        self.addCleanup(t.restore)
        t._resize(800,520)
        t.pg.event.clear()
        events=iter(sequence)
        read=t.read_key
        def click():
            token=next(events)
            targets=[r for r,k in t._pointer_targets if k==token]
            self.assertTrue(targets,token)
            for r,k in t._pointer_targets:
                self.assertTrue(t.screen.get_rect().contains(r),(r,k))
            t.pg.event.post(t.pg.event.Event(t.pg.MOUSEBUTTONDOWN,button=1,pos=targets[0].center))
            return read()
        t.read_key=click
        return t

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame-ce')
    def test_gear_clicks_fit_mixed_shoes_and_replace_a_pair_from_either_side(self):
        self.sim._ensure_nearby_world=lambda *a,**kw: None
        self.inv.items={'core:hide_shoe':1,'core:walking_boot':1,
                        'core:leather_glove':1,'core:riveted_work_gloves':1}
        t=self.inputs([
            'UI_ACTION:slot:right_foot','UI_ACTION:next','UI_ACTION:fit',
            'UI_ACTION:slot:left_foot','UI_ACTION:fit',
            'UI_ACTION:slot:right_hand','UI_ACTION:next','UI_ACTION:fit',
            'UI_ACTION:slot:left_hand','UI_ACTION:remove',
            'UI_ACTION:slot:right_hand','UI_ACTION:fit','ESC'])
        character_panel(self.ctx,t,'Gear')
        self.assertEqual(self.state.player_equipment,
                         {'right_foot':'core:walking_boot','left_foot':'core:hide_shoe',
                          'right_hand':'core:leather_glove'})
        self.assertEqual(self.inv.items,{'core:riveted_work_gloves':1})

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame-ce')
    def test_inline_chart_and_escape_keep_state(self):
        before=self.state.to_dict()
        t=self.inputs(['UI_ACTION:part:neck','UI_ACTION:sheet:Internal','UI_ACTION:part:right_foot','ESC','UI_ACTION:sheet:Nutrition','ESC'])
        character_panel(self.ctx,t,'Anatomy')
        self.assertEqual(before,self.state.to_dict())

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame-ce')
    def test_pack_gear_close_skips_pack(self):
        from worldseed.app import _inventory_menu
        self.inv.add('core:bone_ring',1)
        _inventory_menu(self.ctx,self.inputs(['UI_ACTION:gear','UI_ACTION:close_pack']))

    @unittest.skipUnless(PygameTerminal.available(),'requires pygame-ce')
    def test_pack_to_gear_equip_then_back(self):
        from worldseed.app import _inventory_menu
        self.inv.add('core:bone_ring',1)
        t=self.inputs(['UI_ACTION:gear','UI_ACTION:slot:right_ring','UI_ACTION:fit','UI_ACTION:back','ESC'])
        _inventory_menu(self.ctx,t)
        self.assertEqual(self.state.player_equipment,{'right_ring':'core:bone_ring'})
        self.assertEqual(self.inv.count('core:bone_ring'),0)
        self.assertNotIn('UI_ACTION:open_crafting',{k for r,k in t._pointer_targets})
