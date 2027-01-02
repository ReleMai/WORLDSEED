"""The person on the map, in combat and in loot has one set of possessions."""
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace
import unittest

try:
    import pygame as pg
except ImportError:
    pg = None

from tests.test_homestead_safety import prepared_engine
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.presentation.actor_poses import Pose
from worldseed.presentation.caravan_art import member
from worldseed.presentation.character_models import custom_look, model_surface, npc_look, player_look
from worldseed.presentation.work_motion import command_gesture
from worldseed.sim.commands import FishingCommand, GatherCommand, TacticalCommand, UnequipCommand
from worldseed.systems import aftermath, fighting, road_crew
from worldseed.systems.appearance import STARTING_CLOTHES, starting_appearance, starting_gear
from worldseed.systems.npc_equipment import NPCEquipmentSystem, road_gear
from worldseed.systems.resources import FeatureView
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState, pos_key


class HumanoidEquipment(unittest.TestCase):
    def setUp(self):
        self.sim,_ = prepared_engine(self)
        self.sim._ensure_nearby_world=lambda *a,**kw: None
        self.inv = self.sim.entities.get(self.sim.player_id,Inventory)

    def test_origin_dress_is_removable_and_stays_removed_after_reload(self):
        sim=self.sim
        self.assertEqual(starting_gear("naked_and_afraid"),{})
        for origin in STARTING_CLOTHES:
            state=sim.state
            state.player_appearance=starting_appearance(origin)
            state.player_equipment=starting_gear(origin)
            kit=dict(state.player_equipment)
            self.assertTrue({"shirt","left_foot","right_foot","legs"}<=kit.keys())
            before=Counter(self.inv.items)
            for slot in kit:
                sim.execute(UnequipCommand(sim.player_id,slot))
                self.assertNotIn(slot,dict(player_look(state).gear))
            self.assertEqual(Counter(self.inv.items)-before,Counter(kit.values()))
            restored=LivingWorldState.from_dict(state.to_dict())
            self.assertFalse(player_look(restored).gear)

    def test_worker_has_real_sidearm_and_single_bulk_debit(self):
        sim=self.sim
        town=SettlementState("village","Village",0,0,18,18,20,"","","")
        npc=NPCState("farmer","Finn",32,"farmer",[],10,9,0,town.uid,"",wealth=54)
        kit=NPCEquipmentSystem(sim.state,sim.registry)
        sim.state.settlements[town.uid]=town
        sim.state.npcs[npc.uid]=npc
        sim.npcs.rebuild_spatial_index()
        sim.visible_tiles_set.add(pos_key(10,9,0))
        kit.provision_settlement(town,activation=True)
        self.assertEqual(npc.inventory["core:walking_boot"],2)
        self.assertEqual(npc.equipment["hand"],"core:crude_hoe")
        self.assertEqual(fighting.npc_weapon(sim,npc).id,"core:gilt_stiletto")
        npc.goal="fight"
        self.assertEqual(dict(npc_look(sim,npc,npc.uid).gear)["hand"],"core:gilt_stiletto")
        sim.state.combat_recovery[npc.uid]=sim.clock.minute+40
        npc.tasks=[dict(kind="perform",action="work",started_minute=0)]
        before=Counter(self.inv.items)
        carried=Counter(npc.inventory)
        carried["core:copper_coin"]+=npc.wealth
        tokens=[lot.token for lot in aftermath.belongings(sim,npc)]
        def take(selection):
            sim.execute(TacticalCommand(sim.player_id,npc.uid,"plunder",exchange_id="|".join(selection)))
        for bad in [tokens+tokens[:1],tokens+["stale"]]:
            take(bad)
            self.assertEqual(before,self.inv.items)
        take(tokens)
        take(tokens)
        kit.provision_settlement(town,activation=True)
        self.assertEqual(Counter(self.inv.items)-before,carried)
        self.assertFalse(npc.equipment or npc.inventory or npc.wealth)
        self.assertFalse(npc_look(sim,npc,npc.uid).gear)
        self.assertEqual(validate_sim_state(sim.state.to_dict()),[])

    def test_manifest_identity_and_gear_survive_promotion_and_looting(self):
        view=SimpleNamespace(uid="caravan:87",leader="Ida Brook",goods=())
        for role in ("leader","guard","porter"):
            duty=role if role=="leader" else role+"1"
            uid,sex,age=road_crew.passenger(view.uid,duty)
            if role=="leader":
                sex,age=road_crew.captain(view.leader,road_crew.variant(view.leader,role,0))
            kit=road_gear(role)
            piece=member(view,role)
            person=NPCState(uid,view.leader,age,role,[],0,0,0,"","faction",
                            sex=sex,equipment=kit,inventory=dict(Counter(kit.values())))
            self.assertEqual(piece.person,npc_look(self.sim,person,uid))
            person.equipment.clear()
            self.assertFalse(npc_look(self.sim,person,uid).gear)

    def test_cargo_is_not_a_second_worn_kit_after_plunder(self):
        sim=self.sim
        actor=NPCState("porter","Oren",35,"porter",[],10,9,0,"","",wealth=0,
                       inventory={"core:walking_boot":6},tasks=[{"shipment_uid":"train"}],
                       equipment={"left_foot":"core:walking_boot","right_foot":"core:walking_boot"})
        lot,=aftermath.belongings(sim,actor)
        self.assertEqual(lot.count,2)
        receipts = []
        def received(item, count, pieces):
            receipts.append((item, count))
        self.assertTrue(aftermath._take_lots(sim,actor,lot.token,received))
        self.assertIsNone(aftermath._take_lots(sim,actor,lot.token,received))
        self.assertEqual(receipts, [("core:walking_boot", 2)])
        self.assertEqual(actor.inventory,{"core:walking_boot":4})
        self.assertFalse(actor.equipment)
        self.assertEqual(self.inv.count("core:walking_boot"),2)

    @unittest.skipUnless(pg,"pygame required")
    def test_active_tool_art_tracks_harvest_and_fishing_gear(self):
        sim=self.sim
        look=custom_look("female",starting_appearance("village"))
        def render(command):
            cue=command_gesture(command,(0,0,0),FeatureView("core:oak_tree"),sim.registry,sim)
            pose=cue.pose(Pose(),4)
            return pose.implement,pg.image.tobytes(model_surface(pg,replace(look,pose=pose)),"RGBA")
        for command,first,second in ((GatherCommand(1,1,0),"stone_axe","felling_axe"),
                                    (FishingCommand(1,1,0,"spear"),"fishing_spear","barbed_fishing_trident")):
            self.inv.add("core:"+first,1)
            sim.combat.ready_weapon("core:"+first, self.inv)
            tool,raw=render(command)
            self.assertEqual(tool,"core:"+first)
            self.inv.add("core:"+second,1)
            sim.combat.ready_weapon("core:"+second, self.inv)
            better,image=render(command)
            self.assertEqual(better,"core:"+second)
            self.assertNotEqual(raw,image)
