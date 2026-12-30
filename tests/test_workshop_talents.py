"""Workshop stars are exercised on the same work orders players submit."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed import app
from worldseed.entities.components import Inventory, Vitals
from worldseed.sim.commands import CraftCommand, EatCommand, SpendTalentCommand
from worldseed.systems import talents, progression, workshop_perks as workshop
from worldseed.systems.crafting import batch_recipe
from worldseed.systems.skill_catalog import ATTRIBUTES


class WorkshopTalents(unittest.TestCase):
    def setUp(self):
        self.sim,_ = prepared_engine(self)
        self.inv = self.sim.entities.get(1,Inventory)
        self.vitals = self.sim.entities.get(1,Vitals)
        progression.award(self.sim,100000)

    def buy(self,key,*indexes):
        for index in indexes:
            node=talents.tree(key)[index]
            self.sim.execute(SpendTalentCommand(1,node.id))
            self.assertTrue(talents.owned(self.sim.state,node),node.id)

    def test_every_workshop_path_uses_a_valid_order_and_real_effects(self):
        registry=self.sim.registry
        self.assertEqual(len(workshop.PATHS),98)
        for skill,paths in workshop.PATHS.items():
            self.assertEqual(len(set(rid for rid,*_ in paths)),4)
            for group,(rid,label,product,perks) in enumerate(paths):
                r=registry.recipes[rid]
                item=registry.items[product]
                self.assertEqual(label,r.name)
                self.assertIn(product,r.outputs)
                self.assertEqual(len({name for name,*_ in perks}),4)
                self.assertEqual(workshop.TEACH[skill,f'{group}_pattern'],rid)
                for rule,*args in perks:
                    if rule=='link':
                        self.assertIn(args[0],registry.recipes)
                    elif rule=='swap':
                        self.assertIn(args[0],r.inputs)
                        self.assertIn(args[1],registry.items)
                        self.assertNotEqual(*args)
                    elif rule=='trim':
                        self.assertGreater(r.inputs[args[0]],1)
                    elif rule=='stock':
                        self.assertGreater(r.input_tags[args[0]],1)
                    elif rule=='portable':
                        self.assertEqual(r.station,'core:workbench')
                    elif rule=='jig':
                        self.assertGreater(r.tool_qualities[args[0]],0)
                    elif rule=='fit':
                        self.assertTrue(item.equip_slot)
                        self.assertIn(args[0],ATTRIBUTES)
                    elif rule in ('rations','protein','refresh','feast'):
                        self.assertGreater(item.nutrition,0)
                    elif rule in ('care','grade'):
                        self.assertTrue(r.material_quality or set(item.tags)&{'armor','tool','weapon'})
                    elif rule=='finish':
                        self.assertTrue(r.material_quality)
                    elif rule=='purity':
                        self.assertIn(r.process,('smelt_copper','smelt_iron'))
                    elif rule=='yield':
                        self.assertFalse(r.process or r.material_quality or set(item.tags)&{'armor','tool','weapon'})
                    elif rule=='batch':
                        self.assertFalse(r.process)
                    else:
                        self.assertIn(rule,('dry','steady','market','slag','heat','rhythm'))

    def test_carpenter_changes_location_and_cost_without_changing_global_pattern(self):
        sim=self.sim
        rid='core:wood_storage_box'
        recipe=sim.registry.recipes[rid]
        sim.state.player_crafting_discovery_enabled=True
        before=deepcopy(recipe)
        self.inv.items={'core:wood':2,'core:stout_branch':1,'core:plant_cordage':1}
        self.assertFalse(sim.crafting.can_craft(rid,self.inv,set())[0])
        self.buy('carpentry',5,6,7)
        self.assertFalse(sim.crafting.can_craft(rid,self.inv,set())[0])
        self.buy('carpentry',8)
        with patch.object(sim,'_player_station_ids',return_value=set()):
            raw=deepcopy(sim.state.to_dict())
            row=app._recipe_ui_data(sim.registry,sim,self.inv,[recipe])['recipes'][rid]
            self.assertTrue(row['ready'],row['missing'])
            self.assertEqual(row['station'],'')
            self.assertEqual(row['consumed'],self.inv.items)
            self.assertEqual(raw,sim.state.to_dict())
            self.assertEqual(sim._craft(CraftCommand(1,rid)),row['minutes'])
            self.assertEqual(self.inv.items,{'core:wood_storage_box':1})
        self.assertEqual(recipe,before)
        self.assertFalse(workshop.rank_for(sim.state,'core:craft_planed_board','portable'))

    def test_scaled_discounts_do_not_repeat_on_reinspection(self):
        self.buy('crafting',5,7)
        r=self.sim.registry.recipes['core:plant_cordage']
        qty=r.input_tags['cordage_stock']
        self.inv.items={'core:brush':3*(qty-1)}
        work=batch_recipe(r,3)
        crafting=self.sim.crafting
        for _ in range(3):
            work=crafting.player_order(work,self.inv)
            self.assertEqual(crafting.preview(work,self.inv)['consumed'],self.inv.items)
        self.assertTrue(crafting.craft(r.id,self.inv,set(),batches=3)[0])
        self.assertEqual(self.inv.count('core:brush'),0)

    def test_smelting_bonus_only_after_paying_iron_and_coal(self):
        self.buy('smithing',0,1,2,3,4)
        sim=self.sim
        self.assertTrue(sim.crafting.recipe_is_discovered('core:steel_billet'))
        self.inv.items={'core:iron_ore':2}
        self.vitals.body_temp=39
        with patch.object(sim,'_player_station_ids',return_value={'core:forge'}):
            cmd=CraftCommand(1,'core:iron_bloom')
            sim._craft(cmd)
            self.assertEqual(self.inv.count('core:metal_scraps'),0)
            self.assertEqual(self.vitals.body_temp,39)
            self.inv.add('core:coal',1)
            sim._craft(cmd)
            self.assertEqual(self.vitals.body_temp,40)
            self.assertIn(self.inv.count('core:metal_scraps'),(1,2))
            self.assertEqual(self.inv.count('core:iron_bloom'),1)
            self.assertEqual(self.inv.count('core:iron_ore'),0)
            self.assertEqual(self.inv.count('core:coal'),0)
            self.assertEqual(len(sim.metallurgy.batches()),1)

    def test_special_meal_and_equipped_item_are_required(self):
        self.buy('cooking',0,2)
        self.vitals.stamina=12
        cmd=EatCommand(1,'core:root_broth')
        self.assertFalse(self.sim._eat(cmd))
        self.assertEqual(self.vitals.stamina,12)
        self.inv.add(cmd.item_id,1)
        self.assertTrue(self.sim._eat(cmd))
        self.assertEqual(self.vitals.stamina,14)
        self.buy('armorsmithing',0,2)
        base=self.sim.player_attribute('strength')
        self.sim.state.player_equipment['head']='core:iron_helmet'
        self.assertEqual(self.sim.player_attribute('strength'),base+1)
        self.sim.state.player_equipment.clear()
        self.assertEqual(self.sim.player_attribute('strength'),base)

    def test_material_grade_and_cost_match_the_made_bowl(self):
        self.buy('woodcarving',0,1,2,3,4)
        r=self.sim.registry.recipes['core:wooden_bowl']
        self.inv.items={'core:wood_pieces':2,'core:stone_knife':1}
        self.sim.state.player_readied_weapon = "core:stone_knife"
        crafting=self.sim.crafting
        row=crafting.preview(r,self.inv)
        self.assertEqual(row['consumed'],{'core:wood_pieces':2})
        ok,why,_=crafting.craft(r.id,self.inv,set())
        self.assertTrue(ok,why)
        art=next(a for a in self.sim.state.artifacts.values() if a.base_item=='core:wooden_bowl')
        self.assertEqual(art.quality,row['outputs'][0]['quality'])
        self.assertEqual(self.inv.count('core:wood_pieces'),0)

    def test_care_preserves_fractional_wear_only_for_trained_product(self):
        self.buy('crafting',0,2,3)
        a=self.sim.artifacts.create('core:stone_flake','player',0)
        other=self.sim.artifacts.create('core:stone_flake','merchant',0,owner='merchant')
        self.assertEqual(self.sim.artifacts.condition_loss(a,104),100)
        self.assertEqual(self.sim.artifacts.condition_loss(other,104),104)
        self.assertEqual(self.sim.artifacts.describe_effects(a)['durability_percent'],104)
