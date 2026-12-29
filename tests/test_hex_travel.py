"""The atlas and local walking share one world and one set of actors."""
import unittest
from unittest.mock import patch

from worldseed.core.coords import WorldPos
from worldseed.core.events import MovedEvent
from worldseed.entities.components import Vitals
from worldseed.sim.commands import HexTravelCommand
from worldseed.systems import hex_encounters, hex_path, hex_travel
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import CreatureState, SettlementState, pos_key
from worldseed.world.hex_grid import Hex, at, containing, in_bounds
from tests.test_homestead_safety import prepared_engine


class Grid(unittest.TestCase):
    def test_shared_edges_cover_negative_and_positive_tiles(self):
        for h in [Hex(0,0),Hex(-5,2),Hex(9,-3),Hex(2**36,2**33)]:
            self.assertEqual(containing(h.center),h)
            self.assertEqual(len(set(h.neighbors())),6)
            self.assertTrue(all(h.distance(n)==1 for n in h.neighbors()))
            points = [h.center.moved(x,y) for x in range(-8,9) for y in range(-8,9)]
            self.assertEqual(sum(containing(p)==h for p in points),120)
            for p in points:
                self.assertIn(containing(p),in_bounds(p.x,p.y,1,1))
        target = at(10**6,-500)
        self.assertEqual(Hex(0,0).toward(target).distance(target),Hex(0,0).distance(target)-1)


class Travel(unittest.TestCase):
    def setUp(self):
        self.sim,_ = prepared_engine(self,position=WorldPos(8,10))
        self.sim._ensure_nearby_world = lambda *a,**kw: None
        self.target = containing(self.sim.player_pos).neighbors()[0]
        self.cmd = HexTravelCommand(1,self.target.q,self.target.r)
        self.vitals = self.sim.entities.get(1,Vitals)

    def fort(self,gate):
        town = SettlementState("home","Home",0,0,18,10,100,"","","")
        self.sim.state.settlements["home"] = town
        plan = self.sim.settlement_physicalization
        for y in range(32):
            plan._cells[13,y] = PhysicalizedSettlementCell(
                13,y,"home",structure_piece_id="core:town_gate_wood" if y==gate else "core:town_palisade",
                structure_piece_role="town_gate" if y==gate else "town_wall")
        plan.watch_posts["home"] = (WorldPos(13,gate),)
        return town

    def test_walks_real_steps_detours_and_charges_time_and_provisions(self):
        sim = self.sim
        start,minute,turn = sim.player_pos,sim.clock.minute,sim.turn
        barrier = WorldPos(12,10)
        with patch.object(sim.environment,"fluid_passable",side_effect=lambda p:p!=barrier):
            outcome = sim.execute(self.cmd)
        leg = outcome.travel
        self.assertEqual(leg.stop,"arrived")
        self.assertEqual(sim.player_pos,self.target.center)
        self.assertEqual((leg.steps,leg.minutes,leg.food,leg.water),(12,3,1,2))
        self.assertEqual((sim.turn-turn,sim.clock.minute-minute),(leg.steps,leg.minutes))
        movements = [e for e in outcome.events if isinstance(e,MovedEvent)]
        self.assertEqual(len(movements),leg.steps)
        for event in movements:
            self.assertEqual(event.old,start)
            self.assertEqual(hex_path.distance(start,event.new),1)
            self.assertNotEqual(event.new,barrier)
            start = event.new
        self.assertFalse(sim._hex_travelling)

    def test_rejects_non_adjacent_unknown_actor_and_no_reserves(self):
        sim = self.sim
        start = sim.player_pos,sim.clock.minute,sim.turn
        for cmd in (HexTravelCommand(2,1,1),HexTravelCommand(1,1.0,1),HexTravelCommand(1,40,1)):
            self.assertEqual(sim.execute(cmd).travel.stop,"invalid")
        self.vitals.thirst = 99
        self.assertTrue(hex_travel.unavailable(sim))
        self.assertEqual(sim.execute(self.cmd).travel.stop,"supplies")
        self.assertEqual(start,(sim.player_pos,sim.clock.minute,sim.turn))

    def test_gate_approach_routes_to_actual_opening_and_returns_to_local(self):
        town = self.fort(12)
        town.property_owners["house"]="player"
        leg = self.sim.execute(self.cmd).travel
        self.assertTrue(leg.local)
        self.assertEqual(leg.stop,"gate")
        self.assertEqual(self.sim.player_pos,WorldPos(12,12))
        self.assertFalse(hex_path.owns_settlement(self.sim.state,town.uid))

    def test_hidden_gate_never_steers_and_wall_stops(self):
        self.fort(0)
        leg = self.sim.execute(self.cmd).travel
        self.assertEqual(leg.stop,"wall")
        self.assertEqual(self.sim.player_pos,WorldPos(12,10))

    def test_owner_can_continue_through_real_gate(self):
        self.fort(12).property_owners["home"]="player"
        result = self.sim.execute(self.cmd)
        self.assertEqual(result.travel.stop,"arrived")
        crossings = [e.new for e in result.events if isinstance(e,MovedEvent) and e.new.x==13]
        self.assertEqual(crossings,[WorldPos(13,12)])

    def predator(self):
        c = CreatureState("wolf","core:wolf",16,10,0,100,behavior="pursue",
                          alertness=100,last_threat_turn=0)
        self.sim.state.creatures[c.uid] = c
        self.sim._refresh_combat_candidates()
        return c

    def test_chase_hands_off_at_escape_distance_without_free_attack(self):
        c = self.predator()
        hp = self.vitals.hp
        result = self.sim.execute(self.cmd)
        self.assertTrue(result.travel.local)
        self.assertEqual(result.travel.stop,"danger")
        self.assertLess(c.x,16)
        self.assertEqual(hex_path.distance(self.sim.player_pos,c),hex_encounters.BUFFER)
        self.assertEqual(self.vitals.hp,hp)
        self.assertEqual(self.sim.execute(self.cmd).travel.steps,0)

    def test_actor_snapshot_uses_current_sight_not_persistent_discovery(self):
        c = self.predator()
        before = self.sim.state.to_dict()
        row, = hex_encounters.contacts(self.sim)
        self.assertTrue(row.hostile)
        self.assertEqual(row.uid,c.uid)
        self.assertEqual(before,self.sim.state.to_dict())
        self.sim.visible_tiles_set.remove(pos_key(c.x,c.y,c.z))
        self.assertFalse(hex_encounters.contacts(self.sim))
        self.assertIsNone(hex_encounters.current(self.sim,row))

    def test_critical_supplies_stop_on_first_paid_step(self):
        self.vitals.hunger = 99-hex_travel.CRITICAL_RESERVE_MAX
        leg = self.sim.execute(self.cmd).travel
        self.assertEqual((leg.stop,leg.steps),("supplies",1))
        self.assertEqual(self.sim.player_pos,WorldPos(9,10))
