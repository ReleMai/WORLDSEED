"""Armor choices must survive the command path and only finished titles reach chat."""
from copy import deepcopy
from unittest import TestCase

from tests.test_homestead_safety import prepared_engine
from worldseed.app import _inventory_ui_data, _recipe_ui_data
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.character_models import player_look
from worldseed.sim.commands import CraftCommand, EquipCommand
from worldseed.systems.artifacts import ArtifactSystem
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.crafting_variants import METALS, options, select
from worldseed.systems.gear_traits import CRAFT_NOTICE, craft_notice
from worldseed.systems.metallurgy import MetallurgySystem
from worldseed.systems.state import LivingWorldState


class ArmorOrders(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def test_all_metal_finishes_pay_for_structural_parts_and_match_preview(self):
        tested = set()
        names = set()
        for recipe in self.reg.recipes.values():
            iid = next(iter(recipe.outputs))
            item = self.reg.items[iid]
            if item.category != 'armor' or not options(recipe,self.reg):
                continue
            tested.add(iid)
            for tier in METALS:
                with self.subTest(pattern=iid, tier=tier):
                    state = LivingWorldState(player_knowledge=['tech:smelting','tech:steelmaking'],
                                             player_held_tool='core:bone_needle')
                    art = ArtifactSystem(state,self.reg,b'armor')
                    craft = CraftingSystem(state,self.reg,art,MetallurgySystem(state,self.reg,b'armor'))
                    craft.record_recipe(recipe.id)
                    bill = select(recipe,self.reg,tier)
                    for key,qty in recipe.inputs.items():
                        if key not in ('core:iron_bloom','core:steel_billet'):
                            self.assertEqual(bill.inputs[key],qty)
                    bag = Inventory(dict(bill.inputs))
                    bag.add('core:bone_needle',1)
                    expected = craft.preview(recipe,bag,preference=tier)['outputs'][0]
                    self.assertEqual(expected['material'],'core:'+tier)
                    ok, msg, _ = craft.craft(recipe.id,bag,{'core:forge'},preference=tier)
                    self.assertTrue(ok,msg)
                    made, = state.artifacts.values()
                    self.assertEqual(made.material,expected['material'])
                    self.assertEqual(made.components['gear']['base'],expected['name'])
                    names.add(expected['name'])
                    self.assertEqual(bag.items,{iid:1, 'core:bone_needle':1})
        self.assertEqual(len(tested),6)
        self.assertEqual(len(names),30)
        self.assertFalse(options(self.reg.recipes['core:wood_round_shield'],self.reg))


class CraftEvents(TestCase):
    def setUp(self):
        sim, _ = prepared_engine(self)
        sim._ensure_nearby_world = lambda *a,**kw: None
        sim.building.nearby_station_ids = lambda pos: {'core:forge'}
        sim.player_skill = lambda key: 6
        bonuses = sim.building.environmental_bonuses
        sim.building.environmental_bonuses = lambda p,**kw: dict(bonuses(p,**kw),work_bonus=8)
        sim.state.player_knowledge.append('tech:smelting')
        self.bag = sim.entities.get(1,Inventory)
        self.sim = sim

    def notices(self):
        return [m.message for m in self.sim.log if m.message.startswith(CRAFT_NOTICE)]

    def test_interrupted_shield_announces_once_and_equips_the_previewed_face(self):
        sim, bag = self.sim, self.bag
        iid = 'core:iron_heater_shield'
        sim.crafting.record_recipe(iid)
        for part,n in [('leather',1),('copper_ingot',2),('metal_scraps',4)]:
            bag.add('core:'+part,n)
        before = deepcopy(sim.state.to_dict())
        view = _recipe_ui_data(sim.registry,sim,bag,[sim.registry.recipes[iid]],material_preference='bronze')
        self.assertEqual(before,sim.state.to_dict())
        output = view['recipes'][iid]['outputs'][0]
        self.assertTrue(output['show_finish'])
        self.assertEqual(output['name'],'Bronze Heater Shield')
        deliveries = []
        sim._gathered_callback = lambda cmd, events: deliveries.append(events)
        sim._action_progress_callback = lambda cmd,total,advance: advance(1)
        self.assertFalse(sim.execute(CraftCommand(1,iid,'bronze')).work_completed)
        self.assertFalse(self.notices())
        self.assertFalse(deliveries)
        sim._action_progress_callback = None
        result = sim.execute(CraftCommand(1,iid))
        self.assertTrue(result.work_completed)
        made, = sim.state.artifacts.values()
        self.assertEqual(made.material,'core:bronze')
        self.assertTrue(craft_notice(made))
        (event,), = deliveries
        self.assertEqual((event.item_id, event.amount, event.mark.name, event.mark.material),
                         (iid, 1, made.name, made.material))
        self.assertEqual(dict(event.mark.traits), made.components['gear']['traits'])
        self.assertIn(made.name,result.chat_reply)
        self.assertEqual(self.notices(),[craft_notice(made)])
        self.assertEqual(_inventory_ui_data(sim.registry,bag,sim)['items'][iid]['finish'],made.material)
        sim.execute(EquipCommand(1,iid))
        self.assertEqual(player_look(sim.state).material('offhand'),made.material)
        self.assertFalse(sim.execute(CraftCommand(1,iid,'bronze')).work_completed)
        self.assertEqual(self.notices(),[craft_notice(made)])
        self.assertEqual(len(deliveries), 1)

    def test_batch_reports_each_title_but_no_ordinary_gear(self):
        sim, bag = self.sim, self.bag
        rid = 'core:craft_iron_lamellar_vest'
        sim.crafting.record_recipe(rid)
        for key,qty in sim.registry.recipes[rid].inputs.items():
            bag.add(key,qty*10)
        bag.add('core:steel_billet',10)
        result = sim.execute(CraftCommand(1,rid,'steel',10))
        self.assertTrue(result.work_completed)
        created = list(sim.state.artifacts.values())
        rolls = [(a.name, a.components['gear']['rarity'], a.components['gear']['traits']) for a in created]
        self.assertEqual([(e.mark.name, e.mark.rarity, dict(e.mark.traits)) for e in result.events], rolls)
        self.assertEqual(sum(e.amount for e in result.events), 10)
        titles = [craft_notice(a) for a in created if a.components['gear']['rarity'] in ('Rare','Masterwork')]
        self.assertGreater(len(titles),1)
        self.assertLess(len(titles),len(created))
        self.assertEqual(self.notices(),titles)
        self.assertEqual(result.chat_reply.splitlines(),titles)
