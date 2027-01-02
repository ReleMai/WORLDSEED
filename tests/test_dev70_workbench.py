"""Work orders from learned recipe through a reachable, reservable fixture."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests import test_interior_workstation_ui as stations
from worldseed import app
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry, RecipeDef
from worldseed.entities.components import Inventory
from worldseed.sim.commands import CraftCommand
from worldseed.sim.engine import Simulation
from worldseed.systems.crafting import CraftingSystem
from worldseed.systems.state import LivingWorldState
from worldseed.ui.recipe_orders import RecipeOrder, matches_recipe, terminal_order_rows


class WorkbenchOrderTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def hearth(self):
        sim, plan, hearth, inv, _ = stations.InteriorWorkstationUITests.fixture(
            self, 'core:house_hearth_piece', {'core:wood': 4, 'core:fiber': 3})
        sim.state.player_discovered_recipes = ['core:soap', 'core:cooked_meat', 'core:clay_pot']
        self.assertIn('core:campfire', sim._player_station_ids())
        return sim, plan, hearth, inv

    def test_hearth_quote_and_actual_order_match_after_work_adjustment(self):
        sim, _, _, inv = self.hearth()
        r = self.registry.recipes['core:soap']
        before = deepcopy(sim.state.to_dict()), dict(inv.items)
        quote = app._recipe_ui_data(self.registry,sim,inv,[r],order=RecipeOrder(r.id,3))['recipes'][r.id]
        self.assertEqual((sim.state.to_dict(), inv.items), before)
        self.assertTrue(quote['ready'])
        self.assertEqual(quote['outputs'][0]['qty'], 6)
        self.assertEqual(quote['consumed'], {'core:wood':3, 'core:fiber':3})
        minutes = Simulation._craft(sim,CraftCommand(sim.player_id,r.id,batches=3))
        self.assertEqual(minutes,quote['minutes'])
        self.assertEqual((inv.count('core:soap'), inv.count('core:wood'), inv.count('core:fiber')), (6,1,0))

    def test_station_reserved_between_preview_and_commit(self):
        sim, plan, hearth, inv = self.hearth()
        before = dict(inv.items)
        stations.InteriorWorkstationUITests.reserve(self,sim,plan,hearth)
        Simulation._craft(sim,CraftCommand(sim.player_id,'core:soap',batches=2))
        self.assertEqual(inv.items,before)

    def test_unaffordable_or_invalid_order_never_completes_a_partial_batch(self):
        sim, _, _, inv = self.hearth()
        before = dict(inv.items)
        for count in (0, -1, True, 1.5, 4, 11, 10**15):
            ok, _, duration = sim.crafting.craft('core:soap',inv,{'core:campfire'},batches=count)
            self.assertFalse(ok)
            self.assertEqual(duration,0)
            self.assertEqual(inv.items,before)
        row = app._recipe_ui_data(self.registry,sim,inv,[self.registry.recipes['core:soap']],
                                  order=RecipeOrder('core:soap',4))['recipes']['core:soap']
        self.assertFalse(row['ready'])
        self.assertIn('3/4',row['missing'][0])

    def test_reusable_catalyst_overlap_and_heat_treatment_limit(self):
        r = RecipeDef('test:soap','Soap',{'core:wood':1},{'core:soap':2},12,catalysts={'core:wood':1})
        metal = RecipeDef('test:smelt','Iron',{'core:wood':1},{'core:iron_bloom':1},12,process='smelt_iron')
        reg = SimpleNamespace(items=self.registry.items,recipes={r.id:r,metal.id:metal})
        crafting = CraftingSystem(LivingWorldState(player_crafting_discovery_enabled=False),reg)
        inv = Inventory({'core:wood':4})
        self.assertFalse(crafting.craft(metal.id,inv,set(),batches=2)[0])
        self.assertFalse(crafting.craft(r.id,inv,set(),batches=4)[0])
        self.assertTrue(crafting.craft(r.id,inv,set(),batches=3)[0])
        self.assertEqual(inv.items,{'core:wood':1,'core:soap':6})

    def test_tagged_material_order_keeps_the_preferred_grade(self):
        sim, _, _, inv = self.hearth()
        sim.state.player_discovered_recipes=['core:stone_knife']
        inv.items={'core:stone_flake':2, 'core:tool_handles':2, 'core:hardwood_blank':2, 'core:plant_cordage':2}
        r = self.registry.recipes['core:stone_knife']
        row = app._recipe_ui_data(self.registry,sim,inv,[r],material_preference='refined',
                                  order=RecipeOrder(r.id,2))['recipes'][r.id]
        # Four short-haft units fit in a single ten-unit hardwood blank.
        self.assertEqual(row['consumed']['core:hardwood_blank'],1)
        self.assertTrue(sim.crafting.craft(r.id,inv,set(),batches=2,preference='refined')[0])
        self.assertEqual(inv.count('core:tool_handles'),2)
        self.assertEqual(inv.count('core:hardwood_blank'),1)
        self.assertEqual(inv.count('core:stone_knife'),2)

    def test_keyboard_choices_search_inputs_and_limit_to_affordable_quantities(self):
        sim, _, _, inv = self.hearth()
        r = self.registry.recipes['core:soap']
        quote = app._recipe_ui_data(self.registry,sim,inv,[r])['recipes'][r.id]
        self.assertTrue(matches_recipe(self.registry,r,self.registry.items['core:fiber'].name))
        self.assertEqual([key for key,_ in terminal_order_rows(r,quote,inv,self.registry,'Make')],['1','2','3'])

    def test_filter_order_and_submit_through_retained_workshop(self):
        sim, _, _, inv = self.hearth()
        ctx=SimpleNamespace(sim=sim,registry=self.registry,player_id=sim.player_id,entities=sim.entities)
        calls, frames = [], []
        sim.execute = lambda cmd: calls.append((cmd,Simulation._craft(sim,cmd)))
        keys = iter(['UI_ACTION:workshop_ready','UI_ACTION:search','UI_ACTION:batch:plus',
                     'UI_ACTION:workshop_craft','ESC'])
        def frame(*args,**kw):
            frames.append((kw['data'],[r.key for r in args[2]]))
        term = SimpleNamespace(size=lambda:(120,40), read_key=lambda:next(keys),present_feature_menu=frame)
        with patch.object(app,'prompt_text',return_value=self.registry.items['core:fiber'].name):
            app._crafting_menu_graphical(ctx,term,'workshops','core:campfire')
        self.assertEqual(frames[0][1],['core:soap','core:cooked_meat'])
        self.assertEqual(frames[1][1],['core:soap'])
        self.assertEqual(frames[1][0]['locked_count'],frames[0][0]['locked_count'])
        self.assertEqual(frames[3][0]['recipes']['core:soap']['batches'],2)
        self.assertEqual(frames[-1][0]['recipes']['core:soap']['batches'],1)
        self.assertEqual([cmd for cmd,_ in calls],[CraftCommand(sim.player_id,'core:soap',batches=2)])
        self.assertEqual(inv.count('core:soap'),4)
