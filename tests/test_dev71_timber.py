"""A logging village can supply handcraft without inventing a carpenter's bench."""
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace as Row
import unittest

from tests import test_npc_production_economy as production
from worldseed.core.coords import WorldPos
from worldseed.systems.institutions import InstitutionSystem
from worldseed.systems.resources import FeatureView
from worldseed.systems.settlement_roles import staff_new_settlement
from worldseed.systems.state import LivingWorldState, pos_key
from worldseed.systems.workshops import STATION_PIECE_ALIASES


class TimberVillageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        production.NPCProductionEconomyTests.setUpClass()
        cls.registry = production.NPCProductionEconomyTests.registry

    def fixture(self, role='lumberjack'):
        f = production.NPCProductionEconomyTests().fixture(role, '', 'core:logging_hut_piece')
        f.town.population = 26
        f.town.resource_specializations = ['logging']
        f.npc.work_assignment_day = -1
        f.camp = Row(uid=f.npc.workplace_id, function='logging_camp', destroyed=False, enclosed=False)
        f.physical._skeleton.structures = [f.camp]
        f.physical.structure_by_id = lambda uid: f.camp if uid == f.camp.uid else None
        f.economy.attach_physical_labor_authority(f.professions)
        f.ai.attach_economy(f.economy)
        return f

    def test_new_staff_keep_trade_and_clergy_only_recruit_unbound_adults(self):
        f = self.fixture()
        joiner = replace(f.npc,uid='joiner',occupation='miner',traits=['traditional'])
        spare = replace(f.npc,uid='spare',occupation='healer',workplace_id='')
        child = replace(spare,uid='child',age=12)
        staff_new_settlement(f.town, f.physical._skeleton, [f.npc, joiner], self.registry)
        self.assertEqual(joiner.occupation, 'carpenter')
        f.state.npcs.update({n.uid:n for n in (joiner, spare, child)})
        institutions = InstitutionSystem(f.state, b'roles', f.economy.history)
        institutions.ensure_settlement(f.town.uid)
        self.assertEqual((joiner.occupation,spare.occupation,child.occupation),('carpenter','priest','healer'))

    def test_hut_never_unlocks_a_full_workbench_or_unfinished_bowl(self):
        f = self.fixture('carpenter')
        self.assertNotIn('core:logging_hut_piece', STATION_PIECE_ALIASES)
        f.town.stocks = {'core:wood':1}
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id,'core:woodcraft')
        for proc in self.registry.settlement_processes.values():
            if proc.occupation=='carpenter' and proc.id!='core:woodcraft':
                self.assertEqual(f.professions._station_rows(f.npc,f.town,proc),[])
        steps=f.professions.plan_work(f.npc,f.town,600)
        task=next(t for t in steps if t.get('on_complete')=='profession_process')
        f.npc.inventory={'core:wood':1}
        self.assertFalse(f.professions.complete_process(f.npc,f.town,task,600))
        reservation=f.state.activity_reservations[task['reservation_uid']]
        self.assertEqual(reservation.target_uid,f.physical._skeleton.pieces[0].uid)
        f.npc.x,f.npc.y=reservation.use_x,reservation.use_y
        self.assertEqual(f.activities.progress(reservation.uid,f.npc.uid,600),'active')
        self.assertEqual(f.activities.progress(reservation.uid,f.npc.uid,650),'completed')
        f.camp.destroyed=True
        self.assertFalse(f.professions.complete_process(f.npc,f.town,task,650))
        self.assertEqual(f.npc.inventory,{'core:wood':1})
        f.camp.destroyed=False
        f.npc.x+=10
        self.assertFalse(f.professions.complete_process(f.npc,f.town,task,650))
        f.npc.x=reservation.use_x
        self.assertTrue(f.professions.complete_process(f.npc,f.town,task,650))
        self.assertFalse(f.professions.complete_process(f.npc,f.town,task,650))
        self.assertEqual(f.npc.inventory,{'core:wooden_bowl':1})

    def test_tiny_village_borrows_real_labor_for_logging_and_sells_hauled_timber(self):
        f = self.fixture()
        f.economy._build_labor_pool(f.town)
        labor = dict(f.town.labor_pool)
        self.assertEqual(labor['lumberjack'],0)
        cash = f.town.wealth+f.npc.wealth
        f.economy.ensure_work_assignments(f.town,600)
        self.assertEqual(f.npc.assigned_process_id,'core:logging')
        self.assertEqual(f.town.labor_pool,dict(labor,general=labor['general']-1,lumberjack=1))
        self.assertEqual(f.economy._run_process(f.town,self.registry.settlement_processes['core:logging'],1,0,600),0)
        for minute in range(600,800):
            f.ai.tick_update(minute,WorldPos(0,0))
            if f.town.stocks.get('core:wood',0):break
        self.assertIn(pos_key(5,0,0),f.state.resource_depletion)
        self.assertGreater(f.town.stocks.get('core:wood',0),0)
        grades = f.state.meal_grades[f.town.uid]['core:wood']
        self.assertEqual(sum(grades.values()), f.town.stocks['core:wood'])
        self.assertEqual(f.town.wealth+f.npc.wealth,cash)
        transfers=list(f.state.physical_goods_transfers.values())
        self.assertTrue(any(t.direction=='deposit' and t.container_uid==f.home.uid for t in transfers))
        self.assertTrue(any(t.kind=='npc_output_sale' for t in f.state.market_transactions.values()))

    def test_competing_foresters_skip_live_claim_and_full_pack_leaves_real_pile(self):
        f = self.fixture()
        f.economy.ensure_work_assignments(f.town,600)
        f.professions.resources.feature_at=lambda pos,minute: (
            FeatureView('core:oak_tree','mature') if (pos.x,pos.y) in {(5,0),(7,0)} else None)
        steps=f.professions.plan_work(f.npc,f.town,600)
        task=next(t for t in steps if t.get('on_complete')=='profession_resource')
        other=replace(f.npc,uid='other')
        self.assertEqual(f.professions._tree_target(other,f.town,600)[4],WorldPos(7,0))
        self.assertFalse(f.professions.complete_resource(f.npc,f.town,task,660))
        f.npc.x=other.x=4
        self.assertFalse(f.professions.complete_resource(f.npc,f.town,task,600))
        self.assertFalse(f.professions.complete_resource(f.npc,f.town,task,1600))
        self.assertFalse(f.professions.complete_resource(other,f.town,task,660))
        f.npc.inventory={'core:stone':1000}
        self.assertTrue(f.professions.complete_resource(f.npc,f.town,task,660))
        self.assertFalse(f.professions.complete_resource(f.npc,f.town,task,670))
        self.assertEqual(f.npc.work_hours_today,1)
        key=pos_key(4,0,0)
        pile=f.state.ground_piles[key]
        self.assertGreater(pile.items['core:wood'],0)
        self.assertNotIn('core:wood',f.npc.inventory)
        restored=LivingWorldState.from_dict(f.state.to_dict())
        self.assertEqual(Counter(restored.ground_piles[key].items),Counter(pile.items))
        self.assertEqual(sum(restored.meal_grades['ground:'+key]['core:wood'].values()), pile.items['core:wood'])
        self.assertEqual(restored.resource_depletion,{pos_key(5,0,0):660})
