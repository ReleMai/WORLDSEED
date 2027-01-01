"""Visible, supplied jobs drive the hand animation without running the job."""
from dataclasses import replace
from types import SimpleNamespace as Box
from unittest import TestCase

import pygame as pg

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.entities.components import Inventory
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.character_models import custom_look, model_surface
from worldseed.presentation.player_sprites import DIRECTIONS
from worldseed.presentation.trade_motion import CYCLES
from worldseed.presentation.work_motion import command_gesture, npc_posture
from worldseed.sim.commands import (
    BuyCommand, CargoCommand, CraftCommand, EatMealCommand, GatherCommand, MinePumpCommand, PlayerJobCommand,
    RitualCommand, SurveyMineCommand, TrapVerminCommand, TreatWoundCommand, WaitCommand,
)
from worldseed.systems.appearance import starting_appearance, starting_gear
from worldseed.systems.resources import FeatureView, ResourceSystem
from worldseed.systems.spatial_index import CreatureSpatialMap
from worldseed.systems.state import (
    ActivityReservationState, CreatureState, LivingWorldState, NPCState, StructureInstance, pos_key,
)


class TradeMotion(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def setUp(self):
        self.state = LivingWorldState()
        self.sim = Box(registry=self.registry, state=self.state, visible_tiles_set=set())
        self.worker = NPCState('keeper','Ada',32,'herder',[],0,0,0,'town','')
        self.row = ActivityReservationState('job','keeper','town','work','husbandry','','','fixture',
                                            0,1,0,0,0,0,0,60,status='active',started_minute=0,
                                            metadata={'pen_id':'pen'})
        self.state.activity_reservations['job'] = self.row

    def pose(self, action, *, activity='', **details):
        self.worker.tasks = [dict(kind='activity', action=action, reservation_uid='job', **details)]
        return npc_posture(self.sim, self.worker, Pose(), activity, 10)

    def test_live_pen_requires_a_supplied_lease_and_an_eligible_visible_neighbour(self):
        cow = CreatureState('cow','core:cow',1,0,0,100,domestic=True,pen_id='pen',settlement_id='town')
        self.state.creatures = CreatureSpatialMap({cow.uid:cow})
        self.worker.inventory['core:wheat'] = 1
        def job():
            return self.pose('tend_livestock', process_id='core:livestock_husbandry',
                             on_complete='profession_outdoor')
        self.assertEqual(job().action, 'tend_livestock')
        self.sim.visible_tiles_set.add(pos_key(1,0,0))
        self.assertEqual(self.pose('tend_livestock').action, 'tend_livestock')
        self.row.status = 'reserved'
        self.assertEqual(job(), Pose())
        self.row.status = 'active'
        self.assertEqual(job(), Pose(1,0,'milk'))
        self.assertEqual((self.worker.inventory, cow.last_product_day), ({'core:wheat':1},-1))
        cow.last_product_day = 0
        self.assertEqual(job().action, 'tend_livestock')
        cow.last_product_day, cow.species_id = -1, 'core:sheep'
        self.assertEqual(job().action, 'tend_livestock')
        self.worker.inventory['core:bone_hand_shears'] = 1
        self.assertEqual(job().action, 'shear')
        cow.thirst = 75
        self.assertEqual(job().action, 'water_livestock')
        cow.hunger = 89
        self.assertEqual(job().action, 'feed_livestock')
        del self.worker.inventory['core:wheat']
        self.assertEqual(job().action, 'tend_livestock')

    def test_workers_use_the_current_job_and_order_instead_of_their_title(self):
        self.worker.tasks = [dict(kind='perform',action='worship')]
        self.assertEqual(npc_posture(self.sim,self.worker,Pose(),'praying',10).action, 'pray')
        for job, motion in (('smith_heat','smelt'), ('smith_shape','craft'), ('dock_signon','write'),
                            ('pump_service','pump'), ('carpenter_work','plane'), ('miller_work','grind'),
                            ('weaver_work','weave'), ('brewer_work','brew'), ('tanner_work','tan')):
            self.assertEqual(self.pose(job).action, motion)
        self.assertEqual(self.pose('weaver_work',process_id='core:npc_expansion_craft_quilted_jerkin').action,
                         'sew')
        self.worker.equipment['hand'] = 'core:tensioned_timber_saw'
        self.assertEqual(self.pose('fell_tree'),
                         Pose(0,1,'saw',implement='core:tensioned_timber_saw',at_target=True))

    def test_timed_actions_use_real_stations_and_cargo_operations(self):
        for rid, action in (('weave_cloth','weave'), ('craft_quilted_jerkin','sew'),
                            ('tan_leather_workshop','tan'), ('iron_bloom','smelt'),
                            ('craft_planed_board','plane'), ('brew_small_ale','brew'),
                            ('mill_flour','grind'), ('bone_needle','craft'), ('bone_ring','handcraft')):
            cue = command_gesture(CraftCommand(1,'core:'+rid), registry=self.registry)
            self.assertEqual(cue.action,action,rid)
        for command, action in (
                (CargoCommand(1,'feed_ox'),'feed_livestock'), (CargoCommand(1,'water_ox'),'water_livestock'),
                (CargoCommand(1,'team'),'lead_livestock'), (BuyCommand(1,'town','core:wood'),'trade'),
                (TreatWoundCommand(1,0,'core:bandage'),'bandage'), (EatMealCommand(1,'meal'),'eat_meal'),
                (TreatWoundCommand(1,0,'core:splint'),'treat'),
                (MinePumpCommand(1,0,0,'service'),'pump'), (SurveyMineCommand(1),'survey'),
                (TrapVerminCommand(1),'kneel'), (RitualCommand(1,'spell'),'cast')):
            self.assertEqual(command_gesture(command).action,action)
        self.state.player_employment = dict(specialty='artisan',process='core:cloth_weaving')
        shift = PlayerJobCommand(1,'work','workshop')
        self.assertEqual(command_gesture(shift,registry=self.registry,sim=self.sim).action, 'weave')
        self.state.structures[pos_key(1,0,0)] = StructureInstance('core:campfire',1,0,0)
        self.assertEqual(command_gesture(WaitCommand(1),(0,0,0),sim=self.sim).action, 'wait')
        self.sim.visible_tiles_set.add(pos_key(1,0,0))
        self.assertEqual(command_gesture(WaitCommand(1),(0,0,0),sim=self.sim).action, 'warm')

    def test_gather_keeps_axe_saw_and_pick_distinct_on_real_resources(self):
        self.sim.resources = ResourceSystem(self.state,self.registry,b'trade',None)
        self.sim.player_id = 1
        inv = Inventory({})
        self.sim.entities = Box(get=lambda *_: inv)
        for tool, target, action in (('core:felling_axe','core:oak_tree','chop'),
                                     ('core:tensioned_timber_saw','core:oak_tree','saw'),
                                     ('core:iron_pick','core:surface_boulder','mine')):
            inv.add(tool,1)
            if self.registry.items[tool].weapon_damage:
                self.state.player_held_tool, self.state.player_readied_weapon = '', tool
            else:
                self.state.player_held_tool, self.state.player_readied_weapon = tool, ''
            for dx,dy in ((0,1),(1,0),(0,-1),(-1,0)):
                cue = command_gesture(GatherCommand(1,dx,dy),(0,0,0),FeatureView(target),self.registry,self.sim)
                self.assertEqual(cue.pose(Pose(),4),Pose(dx,dy,action,4,tool,at_target=action=='saw'))
            self.assertEqual(inv.count(tool),1)

    def test_crafting_faces_only_a_visible_matching_table_within_station_reach(self):
        command = CraftCommand(1, 'core:craft_planed_board')
        def plane():
            return command_gesture(command, (0,0,0), registry=self.registry, sim=self.sim)
        for x in (-3, -1, 2):
            key = pos_key(x,0,0)
            self.state.structures[key] = StructureInstance('core:workbench', x, 0, 0)
            self.sim.visible_tiles_set.add(key)
        self.sim.visible_tiles_set.remove(pos_key(-1,0,0))
        self.assertEqual(plane().pose(Pose(), 3), Pose(1,0,'plane',3,at_target=True))
        self.sim.visible_tiles_set.add(pos_key(-1,0,0))
        self.assertEqual(plane().facing, (-1,0))
        self.state.structures[pos_key(-1,0,0)].condition = 0
        self.state.structures[pos_key(2,0,0)].structure_id = 'core:loom'
        self.assertIsNone(plane().facing)
        self.sim.settlement_physicalization = Box(cell_at=lambda p: Box(
            structure_piece_id='',fixture_piece_id='core:carpenter_bench_piece') if p.x==2 else None)
        self.assertEqual(plane().facing, (1,0))

    def test_indoor_weaving_uses_reachable_furniture_and_ignores_external_anchor(self):
        self.state.interior_actors['player'] = Box(x=6000,y=4000)
        furniture = [Box(piece_id='core:vertical_loom_piece',uid='actual',x=5800,y=2600,w=400,h=800),
                     Box(piece_id='core:loom_piece',uid='busy',x=6000,y=4000,w=400,h=800)]
        self.sim.interiors = Box(current_plan=lambda: Box(furniture=furniture),
                                 furniture_use_status=lambda uid: 'available' if uid=='actual' else 'busy')
        gesture = command_gesture(CraftCommand(1,'core:weave_cloth'), (0,0,0),
                                  registry=self.registry, sim=self.sim)
        self.assertEqual(gesture.pose(Pose(), 2), Pose(0,-1,'weave',2,at_target=True))
        self.assertTrue(self.pose('carpenter_work').at_target)

    def test_all_dressed_gestures_are_planted_and_animated_at_every_heading(self):
        for sex in ('male','female'):
            gear = dict(starting_gear('wilderness'), body='core:leather_vest', hand='core:iron_sword')
            player = custom_look(sex,starting_appearance('wilderness'),gear)
            for base in (player, replace(player,player=False,resident=True,clothes='')):
                for direction in DIRECTIONS:
                    for action in CYCLES:
                        frames = set()
                        for phase in range(8):
                            look = replace(base,pose=Pose(*direction,action,phase))
                            frame = model_surface(pg,look)
                            self.assertEqual(frame.get_bounding_rect().bottom,96,(sex,direction,action,phase))
                            frames.add(pg.image.tobytes(frame,'RGBA'))
                        self.assertGreaterEqual(len(frames),5,(sex,direction,action,base.resident))
                self.assertEqual(dict(base.gear),gear)
