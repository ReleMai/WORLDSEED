"""Production from real labor reservations in small, physically active towns."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from tests import test_npc_production_economy as production
from tests.test_phase4_professions import fixture_piece
from worldseed.core.coords import WorldPos
from worldseed.systems.state import CropPlot, LivingWorldState, pos_key


class LocalLaborTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        production.NPCProductionEconomyTests.setUpClass()

    def fixture(self, occupation='carpenter', piece='core:carpenter_bench_piece'):
        f = production.NPCProductionEconomyTests().fixture(occupation, '', piece)
        f.economy.attach_physical_labor_authority(f.professions)
        f.ai.attach_economy(f.economy)
        f.npc.work_assignment_day = -1
        f.town.population = 37
        return f

    def test_zero_rounded_carpenter_post_becomes_a_paid_physical_batch(self):
        f = self.fixture()
        f.town.stocks = {'core:wood': 1}
        f.economy._build_labor_pool(f.town)
        before = dict(f.town.labor_pool)
        self.assertEqual(before['carpenter'], 0)
        cash = f.town.wealth + f.npc.wealth
        f.economy.ensure_work_assignments(f.town, 600)
        self.assertEqual(f.npc.assigned_process_id, 'core:woodcraft')
        self.assertEqual(f.town.labor_pool, dict(before, general=before['general']-1, carpenter=1))
        self.assertEqual(f.town.unemployment, f.town.labor_pool['general'])
        self.assertFalse(f.state.activity_reservations)
        self.assertEqual(f.town.stocks, {'core:wood': 1})
        self.assertFalse(f.npc.inventory)
        proc = f.professions.registry.settlement_processes[f.npc.assigned_process_id]
        self.assertEqual(f.economy._run_process(f.town,proc,1,0,600), 0)
        visited = set()
        for minute in range(600, 780):
            f.ai.tick_update(minute, WorldPos(0,0))
            visited.add((f.npc.x,f.npc.y))
            if f.town.stocks.get('core:wooden_bowl'):
                break
        self.assertGreater(len(visited), 3)
        self.assertEqual(f.town.stocks.get('core:wooden_bowl'), 1)
        self.assertEqual(f.town.stocks.get('core:wood'), 0)
        self.assertFalse(f.npc.inventory)
        self.assertFalse(f.home.items)
        self.assertEqual(f.npc.wealth + f.town.wealth, cash)
        self.assertEqual(f.npc.work_hours_today, 1)
        self.assertEqual([r.kind for r in f.state.market_transactions.values()],
                         ['npc_input_purchase','npc_output_sale'])
        completed = [r for r in f.state.activity_reservations.values() if r.status == 'completed']
        self.assertEqual(len(completed), 1)
        self.assertGreaterEqual(completed[0].completed_minute-completed[0].started_minute,
                                completed[0].duration_minutes)

    def test_two_labor_smith_uses_owned_ore_and_preserves_binding(self):
        f = self.fixture('smith','core:forge_piece')
        f.town.population = 82
        f.town.knowledge = ['tech:smelting']
        f.home.items = {'core:iron_ore':2, 'core:coal':1}
        f.npc.wealth = 0
        f.economy._build_labor_pool(f.town)
        before = dict(f.town.labor_pool)
        self.assertEqual(before['smith'], 1)
        f.economy.ensure_work_assignments(f.town, 600)
        self.assertEqual(f.npc.assigned_process_id,'core:iron_smelt')
        self.assertEqual(f.town.labor_pool,dict(before, general=before['general']-1,smith=2))
        self.assertEqual(f.home.items,{'core:iron_ore':2,'core:coal':1})
        # A new arrival may trigger a same-day rebind during a work trip.
        saved = LivingWorldState.from_dict(f.state.to_dict())
        f.economy.state = saved
        other = replace(saved.npcs[f.npc.uid],uid='npc:aaa',home_id='',workplace_id='',
                        work_assignment_day=-1,assigned_process_id='')
        saved.npcs[other.uid] = other
        f.economy.ensure_work_assignments(saved.settlements[f.town.uid],650)
        self.assertEqual(saved.npcs[f.npc.uid].assigned_process_id,'core:iron_smelt')
        self.assertEqual(other.assigned_process_id,'')

    def test_failed_paid_trip_frees_the_reserved_workbench(self):
        f = self.fixture()
        f.town.stocks = {'core:wood':1}
        f.economy.ensure_work_assignments(f.town,600)
        f.npc.tasks = f.professions.plan_work(f.npc,f.town,600)
        bench, = f.state.activity_reservations.values()
        self.assertEqual(bench.status, 'reserved')
        self.assertEqual(f.npc.tasks[1]['action'], 'commerce_buy')
        cash = f.npc.wealth
        # Another buyer takes the last timber while the carpenter is en route.
        f.town.stocks['core:wood'] = 0
        f.npc.x, f.npc.y = f.town.x, f.town.y
        f.npc.tasks.pop(0)
        f.ai.execute_tick(f.npc,f.town,605,WorldPos(0,0))
        self.assertFalse(f.npc.tasks)
        self.assertEqual(bench.status,'cancelled')
        self.assertEqual(bench.completed_minute,605)
        self.assertEqual(f.npc.wealth,cash)
        self.assertFalse(f.npc.inventory)
        self.assertFalse(f.state.market_transactions)

    def test_no_shift_without_supplies_station_or_unassigned_labor(self):
        for case in ('unaffordable','overloaded','missing fixture','destroyed','no spare labor','unprepared town'):
            with self.subTest(case=case):
                f = self.fixture()
                f.town.stocks = {'core:wood':1}
                if case=='unaffordable':
                    f.npc.wealth = 0
                elif case=='overloaded':
                    f.npc.inventory = {'core:stone':1000}
                elif case=='missing fixture':
                    f.physical._skeleton.pieces.clear()
                elif case=='destroyed':
                    f.physical.structure_by_id = lambda _: SimpleNamespace(destroyed=True)
                elif case=='unprepared town':
                    f.physical._skeleton = None
                else:
                    f.town.population = 1
                    f.town.food_stress = 60
                f.economy._build_labor_pool(f.town)
                before = dict(f.town.labor_pool)
                f.economy.ensure_work_assignments(f.town, 600)
                self.assertEqual(f.town.labor_pool,before)
                self.assertEqual(f.npc.assigned_process_id,'')
                self.assertEqual(f.town.stocks,{'core:wood':1})

    def test_smith_reclaims_owned_metal_before_buying_substitutes(self):
        f = self.fixture('smith','core:forge_piece')
        f.home.items = {'core:rusted_padlock':1}
        f.town.stocks = {'core:bent_door_hinge':1}
        f.npc.wealth = 0
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id, 'core:npc_tagged_reclaim_village_metal')
        tasks = f.professions.plan_work(f.npc,f.town,600)
        self.assertEqual(next(t['inputs'] for t in tasks if t.get('on_complete') == 'profession_process'),
                         {'core:rusted_padlock':1})
        self.assertFalse(any(t.get('action') == 'commerce_buy' for t in tasks))
        self.assertEqual(f.home.items,{'core:rusted_padlock':1})
        self.assertEqual(f.town.stocks,{'core:bent_door_hinge':1})

    def test_owned_recipe_supplies_cannot_realize_a_missing_forge(self):
        f = self.fixture('smith','core:forge_piece')
        f.physical._skeleton = None
        f.home.items = {'core:copper_ingot':1}
        proc = f.professions.registry.settlement_processes['core:npc_expansion_craft_copper_sheet']
        self.assertFalse(f.professions.can_supply_process(f.npc, f.town, proc))
        self.assertIsNone(f.physical._skeleton)
        self.assertFalse(f.state.activity_reservations)
        self.assertEqual(f.home.items,{'core:copper_ingot':1})

    def test_cargo_trip_uses_actual_pickup_and_returns_only_unsold_goods(self):
        for removed, affordable in ((0,2), (0,1), (1,2), (2,2)):
            with self.subTest(removed=removed, affordable=affordable):
                f = self.fixture()
                f.npc.inventory = {'core:wood':3}
                f.home.items = {'core:wood':4}
                f.npc.tasks = f.commerce.plan_surplus(f.npc, f.town, ['core:wood'], 600)
                # The household uses some of the surplus while the worker is en route.
                f.home.items['core:wood'] -= removed
                f.npc.x, f.npc.y = f.home.x, f.home.y
                f.npc.tasks.pop(0)
                pickup = f.npc.tasks.pop(0)
                self.assertTrue(f.commerce.execute(f.npc,f.town,pickup,605))
                self.assertEqual(f.home.items['core:wood'], 2)
                if removed == 2:
                    self.assertFalse(f.npc.tasks)
                    self.assertEqual(f.npc.inventory, {'core:wood':3})
                    continue
                price = f.economy.trade_price(f.town.uid,'core:wood',False)
                f.town.wealth = affordable*price
                cash = f.npc.wealth + f.town.wealth
                f.npc.x, f.npc.y = f.town.x, f.town.y
                f.npc.tasks.pop(0)
                sale = f.npc.tasks.pop(0)
                self.assertEqual(sale['items'], {'core:wood':2-removed})
                self.assertTrue(f.commerce.execute(f.npc,f.town,sale,610))
                self.assertEqual(f.town.stocks['core:wood'], min(2-removed,affordable))
                self.assertEqual(f.npc.wealth + f.town.wealth,cash)
                if affordable == 1:
                    self.assertEqual(f.npc.tasks[-1]['items'], {'core:wood':1})
                    f.npc.x, f.npc.y = f.home.x, f.home.y
                    f.npc.tasks.pop(0)
                    self.assertTrue(f.commerce.execute(f.npc,f.town,f.npc.tasks.pop(0),615))
                    self.assertEqual(f.home.items['core:wood'],3)
                self.assertFalse(f.npc.tasks)
                self.assertEqual(f.npc.inventory, {'core:wood':3})

    def test_farmer_prefers_plantable_turnips_to_water_or_unavailable_wheat(self):
        f = self.fixture('farmer','core:farm_shed_piece')
        f.physical._skeleton.pieces.append(fixture_piece('well','core:stone_well_piece','water',3,3))
        f.physical._skeleton.parcels[0].crop_id = 'core:turnip'
        f.town.crop_ids = ['core:wheat','core:turnip']
        f.economy.workplace_logistics = SimpleNamespace(physicalization=f.physical)
        f.home.items = {'core:turnip_seed':1}
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id,'core:field_turnip')
        tasks = f.professions.plan_work(f.npc,f.town,600)
        self.assertTrue(any(t.get('action')=='farm_plant' for t in tasks))
        self.assertEqual(f.home.items,{'core:turnip_seed':1})

    def test_harvest_precedes_new_planting_even_with_a_stocked_market(self):
        f = self.fixture('farmer','core:farm_shed_piece')
        f.town.crop_ids = ['core:wheat','core:turnip']
        f.home.items = {'core:wheat_seed':1}
        f.town.stocks = {'core:turnip':1000}
        f.state.crops[pos_key(8,8,0)] = CropPlot('core:turnip',8,8,0,0,mature=True)
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id,'core:field_turnip')
        tasks = f.professions.plan_work(f.npc,f.town,600)
        self.assertTrue(any(t.get('action')=='farm_harvest' for t in tasks))
        self.assertEqual(f.town.stocks,{'core:turnip':1000})
