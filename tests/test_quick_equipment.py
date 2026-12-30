"""Input, save and gameplay contracts for the field equipment bar."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import BindQuickSlotCommand, ReadyWeaponCommand, EquipCommand
from worldseed.systems import fighting, lockpicking, quick_equipment
from worldseed.systems.gear_slots import in_hand
from worldseed.systems.resources import FeatureView
from worldseed.systems.state import LivingWorldState
from worldseed.ui.quick_equipment import activate
from worldseed.ui.router import classify_key


class EquipmentTests(unittest.TestCase):
    def setUp(self):
        self.sim, db = prepared_engine(self)
        sim = self.sim
        sim._ensure_nearby_world = lambda *a, **kw: None
        self.ctx = app.GameContext(db, sim.registry, sim.world, sim.entities, sim, sim.player_id)
        self.state = sim.state
        self.inv = sim.entities.get(sim.player_id, Inventory)
        for key in ('felling_axe', 'stone_axe', 'stone_knife', 'stone_pick',
                    'short_bow', 'wood_round_shield', 'lockpick', 'fishing_spear'):
            self.inv.add('core:'+key, 1)

    def press(self, key):
        return activate(self.ctx, None, classify_key(key))

    def bar(self):
        return quick_equipment.slots(self.state, self.inv, self.sim.registry)

    def test_pins_swap_lower_remove_and_persist_without_duplicating_items(self):
        before = self.state.to_dict()
        stock = self.inv.items.copy()
        slots = self.bar()
        self.assertEqual(len(slots),8)
        self.assertNotIn('core:wood',slots)
        self.assertNotIn('core:wood_round_shield',slots)
        self.assertEqual(before,self.state.to_dict())
        with patch('worldseed.ui.quick_equipment.select_menu',return_value=None):
            self.press('UI_BIND:3')
        self.assertEqual(before,self.state.to_dict())
        minute = self.sim.clock.minute
        for key,item in [('2','stone_pick'),('6','felling_axe'),('2','felling_axe')]:
            with patch('worldseed.ui.quick_equipment.select_menu',return_value='core:'+item):
                self.press('UI_BIND:'+key)
        self.assertEqual(minute,self.sim.clock.minute)
        self.assertEqual(self.bar()[1],'core:felling_axe')
        self.assertEqual(self.bar()[5],'core:stone_pick')
        self.press('2')
        self.assertEqual(in_hand(self.state),'core:felling_axe')
        self.assertIsNone(self.sim.combat.readied_weapon(self.inv))
        self.press('6')
        self.assertEqual(self.state.player_readied_weapon,'core:stone_pick')
        self.assertFalse(self.state.player_held_tool)
        app._save(self.ctx,backup=False)
        self.assertEqual(self.ctx.db.verify(),[])
        saved = self.ctx.db.load_sim_state()
        restored = LivingWorldState.from_dict(saved)
        self.assertEqual(restored.player_quick_slots,self.state.player_quick_slots)
        self.assertEqual(in_hand(restored),'core:stone_pick')
        self.press('6')
        self.assertFalse(in_hand(self.state))
        self.assertEqual(self.inv.items,stock)
        self.inv.remove('core:stone_pick',1)
        self.assertIsNone(quick_equipment.shortcut(self.state,self.inv,self.sim.registry,1,'6'))
        self.sim.execute(BindQuickSlotCommand(1,'6',''))
        self.assertNotIn('6',self.state.player_quick_slots)

    def test_legacy_and_invalid_slots(self):
        data = self.state.to_dict()
        data.pop('player_quick_slots')
        self.assertEqual(LivingWorldState.from_dict(data).player_quick_slots,{})
        for invalid in ([], {'0':'core:stone'}, {'1':1}, {'1':'stone'},
                        {'2':'core:stone','3':'core:stone'}):
            raw = dict(data,player_quick_slots=invalid)
            self.assertIn('invalid quick equipment',validate_sim_state(raw))
            with self.assertRaises(ValueError):
                LivingWorldState.from_dict(raw)
        self.sim.execute(BindQuickSlotCommand(1,'1','core:wood'))
        self.assertFalse(self.state.player_quick_slots)

    def test_pack_does_not_supply_work_or_better_tool_and_empty_hands_still_gather(self):
        sim, inv = self.sim, self.inv
        tree = FeatureView('core:oak_tree')
        def preview(feature):
            return sim.resources.harvest_preview(sim.player_pos,inv,feature)
        self.assertFalse(preview(tree)[0])
        self.assertTrue(preview(FeatureView('core:reed_bed'))[0])
        self.assertFalse(sim.resources.tool_power(inv,'pick'))
        self.assertEqual(sim.crafting._best_quality(inv,'cut'),0)
        self.assertEqual(sim.processing._tool_quality(inv,'butcher'),0)
        self.assertEqual(sim.salvaging._best_quality(inv,'cut'),0)
        self.assertIsNone(sim.fishing.gear_for(inv,'spear'))
        self.assertFalse(lockpicking.tool(self.state,inv))
        self.assertEqual(fighting.weapons(sim),[''])
        for iid in ('core:wood_rod','core:fiber_line','core:float_rig'):
            inv.add(iid, 1)
        choices = quick_equipment.candidates(inv, sim.registry)
        self.assertIn('core:wood_rod', choices)
        self.assertNotIn('core:fiber_line', choices)
        self.assertNotIn('core:float_rig', choices)
        sim.execute(ReadyWeaponCommand(1,'core:stone_axe'))
        self.assertTrue(preview(tree)[0])
        self.assertEqual(sim.resources.selected_tool(inv,sim.registry,'axe'),(2,'core:stone_axe'))
        sim.execute(ReadyWeaponCommand(1,'core:stone_knife'))
        self.assertFalse(preview(tree)[0])
        self.assertEqual(sim.processing._tool_quality(inv,'butcher'),2)
        self.assertEqual(sim.crafting._best_quality(inv,'cut'),2)
        self.assertEqual(sim.salvaging._best_quality(inv,'cut'),2)
        self.assertEqual(fighting.weapons(sim),['core:stone_knife',''])
        sim.execute(ReadyWeaponCommand(1,'core:fishing_spear'))
        self.assertEqual(sim.fishing.gear_for(inv,'spear').implement_id,'core:fishing_spear')
        sim.execute(ReadyWeaponCommand(1,'core:lockpick'))
        self.assertEqual(lockpicking.tool(self.state,inv),'core:lockpick')

    def test_offhand_rejects_two_hand_switch_and_unreadied_shots(self):
        sim = self.sim
        sim.execute(EquipCommand(1,'core:wood_round_shield'))
        sim.execute(ReadyWeaponCommand(1,'core:stone_knife'))
        self.press(str(1+self.bar().index('core:short_bow')))
        self.assertEqual(in_hand(self.state),'core:stone_knife')
        self.assertNotIn('core:short_bow',fighting.weapons(sim))
        self.inv.add('core:wood_arrow',1)
        target = SimpleNamespace(hp=10)
        reason = sim.combat.ranged_attack_creature(target,self.inv,0,2,weapon_id='core:short_bow')
        self.assertIn('Equip',reason)
        self.assertEqual(self.inv.count('core:wood_arrow'),1)
        self.assertEqual(target.hp,10)
