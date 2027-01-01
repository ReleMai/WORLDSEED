"""Check the same instance from the pack to an active hand and back."""
from copy import deepcopy
import os
from types import SimpleNamespace
from unittest import TestCase

os.environ.setdefault('SDL_VIDEODRIVER','dummy')
os.environ.setdefault('SDL_AUDIODRIVER','dummy')

from worldseed.app import _inventory_ui_data
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.character_models import player_look
from worldseed.systems import gear_appearance
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.item_inspection import description
from worldseed.ui.pygame_terminal import PygameTerminal
from worldseed.ui.widgets import MenuRow


SWORD = 'core:iron_sword'


class FinishViews(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState(player_readied_weapon=SWORD)
        self.art = ArtifactSystem(self.state, self.reg, b'gear-icons')
        self.sim = SimpleNamespace(state=self.state, artifacts=self.art, _command_container=lambda _:None)

    def make(self, material, quality):
        return self.art.create(SWORD,'smith',10,quality,'core:'+material,origin='craft')

    def test_mixed_stack_uses_leading_piece_without_mutating_items(self):
        for material in ('wood','crude_metal','copper','bronze','iron'):
            self.make(material,45)
        steel = self.make('steel',80)
        pack = Inventory({SWORD:6})
        before = deepcopy(self.state.to_dict())
        row = _inventory_ui_data(self.reg,pack,self.sim)['items'][SWORD]
        self.assertEqual((row['name'],row['finish'],row['count']), ('Sword','core:steel',6))
        self.assertEqual(player_look(self.state).material(),row['finish'])
        self.assertEqual(row['variants'][0],('core:steel',1))
        self.assertEqual(len(row['variants']),6)
        self.assertIn('Steel ×1  ·  In hand',str(description(row,SWORD)))
        self.assertEqual(before,self.state.to_dict())
        self.assertNotIn('_gear_index',before)
        steel.condition=1
        next_piece = self.art.best_owned(SWORD)
        self.assertNotEqual(steel,next_piece)
        self.assertEqual(player_look(self.state).material(),next_piece.material)
        self.assertEqual(_inventory_ui_data(self.reg,pack,self.sim)['items'][SWORD]['finish'],next_piece.material)

    def test_reload_transfer_and_break_do_not_leave_a_visible_ghost(self):
        a = self.make('copper',65)
        state = LivingWorldState.from_dict(self.state.to_dict())
        gear_appearance.rebuild(state,self.reg)
        art = ArtifactSystem(state,self.reg,b'gear-icons')
        self.assertEqual(gear_appearance.material_for(state,SWORD),'core:copper')
        art.transfer_uid(a.uid,'smith',20,'transfer')
        self.assertEqual(gear_appearance.material_for(state,SWORD),'')
        self.assertEqual(gear_appearance.material_for(state,SWORD,'smith'),'core:copper')
        art.wear(SWORD,'smith',1000,21)
        self.assertFalse(state._gear_index)

    def test_pack_excludes_a_better_shield_currently_on_the_other_arm(self):
        shield = 'core:iron_heater_shield'
        worn = self.art.create(shield,'smith',10,95,'core:steel',origin='craft')
        self.art.create(shield,'smith',11,25,'core:copper',origin='craft')
        self.state.player_equipment['offhand'] = shield
        self.state.player_equipped_artifacts['offhand'] = worn.uid
        info = _inventory_ui_data(self.reg,Inventory({shield:1}),self.sim)
        self.assertEqual(info['items'][shield]['finish'],'core:copper')
        self.assertEqual(player_look(self.state).material('offhand'),'core:steel')

    def panel(self):
        t = PygameTerminal(1280,900)
        t.enter()
        self.addCleanup(t.restore)
        return t

    def test_icon_cache_switches_finishes_and_preserves_the_untinted_icon(self):
        t = self.panel()
        box = t.pg.Rect(56,40,44,44)
        def pixels(material):
            t.screen.fill((10,20,15),box)
            t._panel_item_icon(SWORD,box,material)
            return t.pg.image.tobytes(t.screen.subsurface(box),'RGB')
        first = pixels('')
        variants = {pixels('core:'+key) for key in ('wood','crude_metal','copper','bronze','iron','steel')}
        self.assertEqual(len(variants),6)
        self.assertNotIn(first,variants)
        self.assertEqual(pixels(''),first)

    def test_direct_picker_and_max_fit_both_browsers_at_multiple_sizes(self):
        t = self.panel()
        keys = ('auto','recovered','wood','crude_metal','copper','bronze','iron','steel')
        options = [dict(key=k,preferences=[k],outputs=[dict(id=SWORD,material='core:'+k,quality=52)])
                   for k in keys]
        item = dict(name='Sword',outputs=[dict(id=SWORD,qty=1,name='Bronze Sword',material='core:bronze')],
                    description='Fit the blade.',skill='crafting',skill_level=4,difficulty=2,
                    batch_limit=10,batches=1,max_batches=4,material_choices=options,
                    material_preference='bronze',ready=True,inputs=[dict(id='core:wood',have=2,need=1)])
        data = dict(recipes={'sword':item},types=[('all','All',6),('tool','Tools',3),
                    ('weapon','Weapons',2),('armor','Armor',1)],selected_type='weapon')
        before = deepcopy(data)
        for w,h in ((640,480),(740,500),(1120,820)):
            # A narrower physical display also lowers the normal 740×500 minimum.
            t.screen = t.pg.display.set_mode((w+16,h+16))
            t._floating_panels['crafting'] = dict(x=8,y=8,w=w,h=h)
            for panel in ('crafting_unified','workshop_station'):
                t.present_feature_menu(panel,'Craft',[MenuRow('sword','Sword')],0,data=data,total=1)
                controls = {value:box for box,value in t._pointer_targets}
                for token in ['material:'+k for k in keys]+['type:weapon','batch:max','batch:plus']:
                    action = 'UI_ACTION:'+token
                    box = controls[action]
                    self.assertTrue(t.pg.Rect(8,8,w,h).contains(box),(panel,w,h,action,box))
                    self.assertEqual(t._hit_token(box.center),action)
                self.assertGreater(t._panel_detail_view[1].h,60)
        self.assertEqual(data,before)
