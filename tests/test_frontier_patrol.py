"""Fixed-tick guards, actual road cargo, raids and overland handoff."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from worldseed.core.coords import WorldPos, split_world
from worldseed.entities.components import Vitals
from worldseed.sim.commands import HexTravelCommand
from worldseed.systems import encounter, frontier_patrol, hex_encounters, hex_path
from worldseed.systems.caravan_routes import RoadTrace
from worldseed.systems.state import (CaravanState, LivingWorldState, NPCState, SettlementState,
                                     TradeRouteState, pos_key)
from worldseed.world.hex_grid import containing
from worldseed.world.chunk import Chunk


class PatrolTests(unittest.TestCase):
    def setUp(self):
        self.sim,_ = prepared_engine(self,position=WorldPos(8,10))
        self.sim._ensure_nearby_world = lambda *a,**kw: None
        self.state = self.sim.state
        self.town = SettlementState("town","Home",0,0,14,10,60,"","","local",stocks={"core:wood":2})
        self.state.settlements["town"] = self.town
        self.d = self.state.frontier["town"] = dict(
            faction="road:town",town="town",member=False,warned="",truce=0,heat=0,
            parley="",roster=[],captives={},loot={},raided=-1,
            name="Red Kites",jobs={},rank=0,camp=[],stores={},sentence=0,
            key="",cleared=False,cant="Avelin",
            doors={"guardhouse":[11,17],"raider_tent":[12,11],"loot_tent":[15,10]},
            sites={"guardhouse":"structure:guard","raider_tent":"structure:tent",
                   "loot_tent":"structure:store"})
        plan = self.sim.settlement_physicalization
        plan.market_points["town"] = WorldPos(13,10)
        plan._structures["structure:store"] = SimpleNamespace(destroyed=False)

    def actor(self,role,x,y):
        bandit = role not in ("guard","scout","courier")
        uid = ("bandit:" if bandit else "office:")+role
        gear = "core:hook_blade" if bandit else "core:watch_pike"
        actor = NPCState(uid,role,30,role,[],x,y,0,"" if bandit else self.town.uid,
            self.d["faction"] if bandit else self.town.faction_id,backstory=dict(district=self.town.uid,
            post="raider_tent" if bandit else "guardhouse",face="2"),
            equipment={"hand":gear},inventory={gear:1})
        self.state.npcs[uid] = actor
        self.d["roster"].append(uid)
        self.sim.npcs.rebuild_spatial_index()
        return actor

    def jail(self,site):
        from tests.test_frontier_company import district
        sim = self.sim
        _,town,skeleton = district(sim.registry)
        sim.state.frontier[town.uid] = sim.state.frontier.pop(self.town.uid)
        self.d["town"] = town.uid
        self.town = sim.state.settlements[town.uid] = town
        physical = sim.settlement_physicalization
        physical._active_settlement_ids = (town.uid,)
        physical._skeletons[town.uid] = skeleton
        physical._index_skeleton(town.uid,skeleton)
        sim.property_security.sync_active()
        jail = next(s for s in skeleton.structures if s.function==site)
        self.d["doors"][site] = list(jail.entrance)
        self.d["sites"][site] = jail.uid
        plan = sim.interiors.prepare_workplace(jail.uid)
        door = WorldPos(*jail.entrance)
        for key in {split_world(door.moved(0,i))[0] for i in range(5)}:
            chunk = Chunk.empty(key)
            for i in range(len(chunk.terrain)):
                chunk.terrain[i] = sim.registry.terrain_index("core:grass")
            sim.world.cache.put(key,chunk)
        return door,plan

    def test_guard_takes_wounded_recruit_at_prison_and_preserves_equipment(self):
        door,plan = self.jail("prison")
        guard = self.actor("guard",door.x,door.y+2)
        recruit = self.actor("raider",door.x,door.y+1)
        recruit.hp = 17
        recruit.tasks.append(dict(kind="move",x=0,y=0))
        frontier_patrol.outside(self.sim,guard,480)
        self.assertEqual(self.d["captives"][recruit.uid]["site"],"prison")
        self.assertFalse(recruit.tasks)
        self.assertEqual(recruit.hp,17)
        restored = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(restored.npcs[recruit.uid].inventory,{"core:hook_blade":1})
        self.assertEqual(restored.interior_actors[recruit.uid].space_id,plan.uid)
        self.assertEqual(restored.frontier[self.town.uid]["captives"],self.d["captives"])

    def test_stockade_respects_range_access_combat_and_cell_capacity(self):
        from worldseed.systems import custody
        door,plan = self.jail("stockade")
        raider = self.actor("raider",door.x,door.y+3)
        guard = self.actor("guard",door.x,door.y+2)
        guard.hp = 10
        frontier_patrol.outside(self.sim,raider,481)
        self.assertNotIn(guard.uid,self.d["captives"])
        raider.y -= 1
        guard.y -= 1
        self.sim.npcs.rebuild_spatial_index()
        entrance = self.sim.property_security.door_at(door)
        entrance.locked = True
        frontier_patrol.outside(self.sim,raider,481)
        self.assertNotIn(guard.uid,self.d["captives"])
        entrance.locked = False
        self.state.tactical_foe = guard.uid
        frontier_patrol.outside(self.sim,raider,481)
        self.assertNotIn(guard.uid,self.d["captives"])
        self.state.tactical_foe = ""
        courier = self.actor("courier",door.x,door.y)
        self.assertTrue(custody.hold(self.sim,self.d,"stockade",courier.uid))
        frontier_patrol.outside(self.sim,raider,481)
        self.assertEqual(self.state.interior_actors[guard.uid].space_id,plan.uid)
        self.assertNotEqual(self.d["captives"][guard.uid]["room"],self.d["captives"][courier.uid]["room"])
        scout = self.actor("scout",door.x,door.y+1)
        scout.hp = 11
        frontier_patrol.outside(self.sim,raider,481)
        self.assertNotIn(scout.uid,self.state.interior_actors)
        self.assertEqual(len(self.d["captives"]),2)

    def test_no_prison_transfer_of_chief_foreign_or_healthy_recruits(self):
        door,_ = self.jail("prison")
        guard = self.actor("guard",door.x,door.y+2)
        chief = self.actor("chieftain",door.x,door.y+1)
        self.d["chief"] = chief.uid
        self.d["jobs"]["bounty"] = "active"
        chief.hp = 10
        frontier_patrol.outside(self.sim,guard,481)
        self.assertFalse(self.d["captives"])
        chief.x -= 10
        other = self.actor("lookout",door.x,door.y+1)
        other.hp = 18
        frontier_patrol.outside(self.sim,guard,481)
        self.assertFalse(self.d["captives"])
        other.hp = 17
        other.backstory["district"] = "neighbor"
        frontier_patrol.outside(self.sim,guard,481)
        self.assertFalse(self.d["captives"])

    def test_market_raid_then_physical_delivery_conserves_ledger_and_survives_save(self):
        npc = self.actor("raider",14,10)
        self.d.update(member=True,rank=1)
        self.sim.npcs.tick_update(480,self.sim.player_pos)
        self.assertEqual(self.town.stocks["core:wood"],1)
        self.assertEqual(npc.inventory["core:wood"],1)
        self.assertEqual(npc.backstory["plunder"],"core:wood")
        self.assertFalse(self.d["loot"])
        state = LivingWorldState.from_dict(self.state.to_dict())
        self.assertEqual(state.npcs[npc.uid].backstory["plunder"],"core:wood")
        self.assertEqual(state.frontier["town"]["raided"],480)
        self.sim.npcs.tick_update(481,self.sim.player_pos)
        self.assertEqual(self.d["loot"],{"core:wood":1})
        self.assertNotIn("core:wood",npc.inventory)
        self.assertNotIn("plunder",npc.backstory)
        self.assertEqual(self.town.stocks["core:wood"],1)
        self.assertEqual(len(self.state.market_transactions),1)

    def test_real_road_trace_is_raided_even_outside_player_sight(self):
        npc = self.actor("raider",14,10)
        self.d.update(member=True,rank=1)
        road = TradeRouteState("road:a","town","town",1,10,35,
                               waypoints=["0,0"],physical_route_id="road")
        self.state.trade_routes[road.uid] = road
        c = CaravanState("caravan:61","town","town",{"core:wood":3},60,480,980,
            route_id=road.uid,leader="Bryn Vale",home_uid="town",market_uid="town",
            wagons=1,porters=0,guards=0,capacity=18)
        self.state.caravans[c.uid] = c
        cells = tuple((x,10) for x in range(10,18))
        self.sim.settlement_physicalization.caravan_roads = {"road":RoadTrace("0,0",cells)}
        self.sim.economy.freight.reindex()
        self.assertIn(c.uid,{c.uid for c in hex_encounters.contacts(self.sim)})
        self.sim.visible_tiles_set.discard(pos_key(13,10,0))
        self.assertNotIn(c.uid,{c.uid for c in hex_encounters.contacts(self.sim)})
        frontier_patrol.outside(self.sim,npc,480)
        self.assertEqual(c.goods,{"core:wood":2})
        self.assertEqual(c.cargo_value,2*self.sim.economy._import_price(self.town,"core:wood"))
        self.assertEqual(npc.inventory["core:wood"],1)
        self.assertEqual(self.town.stocks["core:wood"],2)

    def test_ambush_stops_actual_moving_wagon_only_at_contact(self):
        npc = self.actor("raider",14,11)
        npc.backstory["bunk"] = "0"
        self.d.update(member=True,rank=1)
        road = TradeRouteState("road:a","town","town",1,10,35,
                               waypoints=["0,0"],physical_route_id="road")
        self.state.trade_routes[road.uid] = road
        train = CaravanState("caravan:52","town","town",{"core:iron_ore":5},60,300,800,
            route_id=road.uid,leader="Ana Vale",home_uid="town",market_uid="town",
            wagons=1,porters=1,guards=0,capacity=18)
        self.state.caravans[train.uid] = train
        cells = tuple((x,10) for x in range(10,24))
        self.sim.settlement_physicalization.caravan_roads = {"road":RoadTrace("0,0",cells)}
        self.sim.economy.freight.reindex()
        with patch.object(frontier_patrol,"_sight",return_value=False):
            frontier_patrol.outside(self.sim,npc,480)
        self.assertEqual(train.held_minutes,0)
        self.assertEqual(train.goods["core:iron_ore"],5)
        npc.x,npc.y = 14,11
        frontier_patrol.outside(self.sim,npc,481)
        self.assertEqual((train.halt_until,train.held_minutes,train.arrive_minute),(486,5,805))
        self.assertEqual(train.goods["core:iron_ore"],4)
        self.assertEqual(npc.inventory["core:iron_ore"],1)
        self.assertFalse(self.d["loot"])

    def test_delivery_by_hand_when_fence_occupies_the_doorstep(self):
        npc = self.actor("raider",14,11)
        keeper = self.actor("fence",15,11)
        self.d.update(member=True,rank=1)
        npc.inventory["core:wood"] = 1
        npc.backstory["plunder"] = "core:wood"
        self.state.tactical_foe = keeper.uid
        frontier_patrol.outside(self.sim,npc,480)
        self.assertFalse(self.d["loot"])
        npc.x,npc.y = 14,11
        self.state.tactical_foe = ""
        frontier_patrol.outside(self.sim,npc,481)
        self.assertEqual(self.d["loot"],{"core:wood":1})
        self.assertNotIn("core:wood",npc.inventory)
        self.assertNotIn("core:wood",keeper.inventory)

    def test_chief_move_and_guard_fight_use_real_wounds(self):
        chief = self.actor("chieftain",14,10)
        guard = self.actor("guard",15,10)
        self.d.update(member=True,rank=1)
        weapon,move = encounter.npc_move(self.sim,chief)
        self.assertEqual(move,frontier_patrol.strike(chief))
        self.assertIsNotNone(weapon)
        with patch("worldseed.systems.frontier_patrol.hash_u64",return_value=0):
            frontier_patrol.outside(self.sim,chief,480)
        self.assertTrue(guard.wounds)
        self.assertLess(guard.hp,100)
        self.assertFalse(self.state.tactical_foe)

    def test_guard_walks_then_negotiates_then_enforces_heat(self):
        guard = self.actor("guard",11,10)
        self.d["heat"] = 25
        self.sim.npcs.tick_update(480,self.sim.player_pos)
        self.assertEqual(self.d["parley"],guard.uid)
        self.d["heat"] = 65
        self.sim.npcs.tick_update(481,self.sim.player_pos)
        self.assertEqual(self.state.tactical_foe,guard.uid)
        self.assertFalse(self.d["parley"])
        self.state.tactical_foe = ""
        self.d["heat"] = 0
        self.sim.npcs.tick_update(482,self.sim.player_pos)
        self.assertEqual(guard.goal,"patrol")
        self.assertGreater(guard.y,10)
        self.assertIn(guard,self.sim.npcs.nearby_npcs(WorldPos(guard.x,guard.y),0))

    def test_stealth_and_membership_block_attack_but_leave_friendly_sprite(self):
        npc = self.actor("raider",11,10)
        self.state.player_stealth_mode = True
        with patch.object(self.sim.stealth,"witnesses",return_value=()):
            self.assertFalse(hex_encounters.intercepted(self.sim))
        self.state.player_stealth_mode = False
        self.d.update(member=True,rank=1)
        row, = hex_encounters.contacts(self.sim)
        self.assertFalse(row.hostile)
        self.assertEqual(row.uid,npc.uid)
        self.assertFalse(hex_encounters.intercepted(self.sim))

    def test_roadside_pursuit_uses_indexes_and_leaves_escape_buffer(self):
        npc = self.actor("raider",16,10)
        target = containing(self.sim.player_pos).neighbors()[0]
        hp = self.sim.entities.get(1,Vitals).hp
        result = self.sim.execute(HexTravelCommand(1,target.q,target.r))
        self.assertEqual(result.travel.stop,"danger")
        self.assertEqual(self.state.tactical_foe,npc.uid)
        self.assertLess(npc.x,16)
        self.assertEqual(hex_path.distance(npc,self.sim.player_pos),hex_encounters.BUFFER)
        self.assertEqual(self.sim.entities.get(1,Vitals).hp,hp)
        self.assertIn(npc,self.sim.npcs.nearby_npcs(WorldPos(npc.x,npc.y),0))

    def test_out_of_range_parley_releases_for_another_speaker(self):
        guard = self.actor("guard",11,10)
        self.d["heat"] = 25
        self.sim.npcs.tick_update(480,self.sim.player_pos)
        self.assertEqual(self.d["parley"],guard.uid)
        guard.x = 26
        scout = self.actor("scout",10,10)
        frontier_patrol.outside(self.sim,scout,481)
        self.assertEqual(self.d["parley"],scout.uid)
        self.d["heat"] = 0
        frontier_patrol.outside(self.sim,scout,482)
        self.assertFalse(self.d["parley"])
