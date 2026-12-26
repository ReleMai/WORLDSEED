"""Generated occupations and local encounters use the physical town."""
from copy import deepcopy
from types import SimpleNamespace as Row
import unittest

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.ai import NPCSystem
from worldseed.systems.generation import ProceduralSocietyGenerator
from worldseed.systems.settlement_roles import staff_new_settlement
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState


class VillageLifeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.town = SettlementState('town', 'Dale', 0, 0, 0, 0, 37, 'c','r','f',
                                    resource_specializations=['farming'], stocks={'core:wood': 3})
        self.state = LivingWorldState()
        self.state.settlements['town'] = self.town
        self.people = [NPCState(str(i), 'Resident', 25, role, [], i, 0, 0, 'town', 'f')
                       for i,role in enumerate(('miner','guard','tanner','priest'))]
        self.state.npcs = {n.uid:n for n in self.people}
        self.ai = NPCSystem(self.state,b'village',None,world=Row(is_passable=lambda p:True))
        self.sk = Row(
            structures=[Row(uid=f, function=f, destroyed=False) for f in
                        ('barn','shrine','bakery','clinic','watchhouse')],
            pieces=[Row(structure_plan_id='clinic',piece_id='core:herbalist_table_piece'),
                    Row(structure_plan_id='bakery',piece_id='core:bakery_oven_piece')],
            parcels=[Row(kind='farm')], plan=Row(gateway_cells=[(5,1),(1,0),(1000,0)]))

    def test_staff_farm_and_supplied_station_before_equipment_is_issued(self):
        reverse = deepcopy(self.people[::-1])
        for people in (self.people,reverse):
            staff_new_settlement(self.town,self.sk,people,self.reg)
        self.assertEqual(self.people, reverse[::-1])
        self.assertEqual([n.occupation for n in self.people], ['farmer','guard','healer','priest'])
        self.assertEqual(self.town.stocks, {'core:wood':3})
        ProceduralSocietyGenerator(b'x', self.reg).supply_starting_equipment(self.town,self.people)
        self.assertEqual(self.town.stocks['core:crude_hoe'],1)
        self.assertNotIn('core:iron_pick',self.town.stocks)
        self.assertEqual(self.town.population,37)

    def test_absent_parcel_and_destroyed_clinic_cannot_supply_jobs(self):
        self.sk.parcels.clear()
        self.sk.structures[3].destroyed = True
        staff_new_settlement(self.town,self.sk,self.people,self.reg)
        self.assertFalse({'farmer','healer'} & {n.occupation for n in self.people})

    def test_local_guard_visits_real_gates_and_keeps_nearby_claim_duty(self):
        far=Row(uid='claim', x=670,y=460)
        self.ai.attach_route_planner(Row(territory_target_for_settlement=lambda uid:far))
        self.ai.settlement_physicalization=Row(skeleton_for=lambda uid:self.sk,
            destination_for_function=lambda uid,kinds:WorldPos(0,1))
        guard=self.people[1]
        visits=set()
        for minute in (480,540,600):
            self.ai.generate_plan(guard,self.town,minute,'guard')
            step,action = guard.tasks
            self.assertEqual(action['action'],'guard')
            visits.add((step['x'],step['y']))
        self.assertEqual(visits,{(1,0),(0,1),(5,1)})
        far.x,far.y=4,3
        self.ai.generate_plan(guard,self.town,600,'guard')
        self.assertEqual(guard.tasks[-1]['action'],'territory_guard')

    def test_unmet_social_need_cannot_displace_all_future_shifts(self):
        from worldseed.systems.npc_schedule import schedule_at
        farmer=self.people[0]
        farmer.occupation='farmer'
        farmer.workplace_id='barn'
        farmer.goal='socialize'
        farmer.needs.update(social=100,learning=100,faith=100)
        farmer.hunger=farmer.thirst=farmer.rest=0
        minute=next(t for t in range(0,1440,15)
                    if schedule_at(farmer,self.ai.seed,t).activity=='work')
        self.assertEqual(self.ai.select_utility_goal(farmer,self.town,minute)[0],'work')
        farmer.thirst=90
        self.assertEqual(self.ai.select_utility_goal(farmer,self.town,minute)[0],'drink')

    def test_conversation_needs_arrival_and_is_reciprocal_only_once(self):
        a,b=self.people[:2]
        a.goal=b.goal='socialize'
        a.needs['social']=b.needs['social']=60
        self.ai.generate_plan(a,self.town,1050,'socialize')
        self.assertEqual(a.tasks[-1]['target'],b.uid)
        self.ai.execute_tick(a,self.town,1050,WorldPos(0,0))
        self.ai.execute_tick(a,self.town,1051,WorldPos(0,0))
        self.assertFalse(a.memories)
        self.ai.execute_tick(a,self.town,1066,WorldPos(0,0))
        self.ai._socialize(b,a,1066)
        for actor,other in ((a,b),(b,a)):
            self.assertEqual(actor.needs['social'],25)
            self.assertEqual(actor.relationships[other.uid]['familiarity'],2)
            self.assertEqual(len(actor.memories),1)
        b.x=12
        self.ai._socialize(a,b,1120)
        b.x=1
        b.tasks=[{'kind':'activity','reservation_uid':'busy'}]
        self.ai._socialize(a,b,1121)
        self.assertEqual(len(a.memories),1)
