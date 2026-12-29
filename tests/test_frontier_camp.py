"""The v17 camp occupies planned land, never an invisible parallel roster."""
import unittest
from collections import Counter
from copy import deepcopy

from tests.test_frontier_company import district
from tests.test_homestead_safety import prepared_engine
from tools.audit_settlement_layouts import inspect_skeleton
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems import frontier_raids, outlaws
from worldseed.systems.frontier_sites import SITES
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.state import FactionState, LivingWorldState


class CampTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)
        cls.world,cls.town,cls.plan = district(cls.registry,17)

    def test_orders_and_legacy_rebuild(self):
        old = district(self.registry,16)[2]
        self.assertFalse(any(p.role.startswith("camp_") for p in old.pieces))
        self.assertEqual(self.plan.fingerprint,district(self.registry,17)[2].fingerprint)
        self.assertEqual(old.fingerprint,district(self.registry,16)[2].fingerprint)
        self.assertEqual(inspect_skeleton(self.world,self.registry,self.plan,True),[])

    def test_connected_ring_and_real_frontage(self):
        plan = self.plan
        sid = self.town.uid
        physical = SettlementPhysicalizationSystem(self.world,self.registry,None,None)
        physical._index_skeleton(sid,plan)
        ring = {(p.x,p.y):p for p in plan.pieces if p.role in ("camp_wall","camp_gate")}
        self.assertGreater(len(ring),80)
        for (x,y),piece in ring.items():
            shape = "".join(name for name,dx,dy in (("n",0,-1),("s",0,1),("e",1,0),("w",-1,0))
                            if (x+dx,y+dy) in ring)
            self.assertEqual(len(shape),2)
            self.assertEqual(physical.passable(WorldPos(x,y)),piece.role=="camp_gate")
            if piece.role=="camp_wall":
                self.assertEqual(piece.piece_id,"core:camp_wall_"+shape)
        trail = physical.ambush_paths[sid]
        self.assertEqual(1,sum(p.role=="camp_gate" for p in ring.values()))
        self.assertEqual(ring[trail[-1]].role,"camp_gate")
        self.assertGreaterEqual(len(trail),10)
        self.assertGreaterEqual(len(physical.cell_at(WorldPos(*trail[0])).road_ids),2)
        for (a,b),(x,y) in zip(trail,trail[1:]):
            self.assertEqual(abs(x-a)+abs(y-b),1)
            self.assertTrue(physical.passable(WorldPos(x,y)))
        self.assertGreaterEqual(max(abs(trail[-1][i]-256) for i in (0,1)),60)
        self.assertEqual(physical.cell_at(physical.bounty_points[sid]).fixture_piece_id,"core:bounty_board")
        shells = {s.function:s for s in plan.structures if s.function in SITES}
        self.assertEqual(shells.keys(),SITES.keys())
        for site in shells.values():
            front = WorldPos(*site.entrance).moved(0,1)
            self.assertTrue(physical.passable(front))
            self.assertTrue(physical.cell_at(front).road_ids,site.function)
        counts = Counter(p.piece_id for p in plan.pieces if p.role=="camp_fixture")
        self.assertEqual(counts,{"core:camp_cage":2,"core:camp_bonfire":2,
                                "core:camp_trash":18,"core:camp_sleep_tent":6})

    def test_reprojected_regional_corridor_keeps_clear_of_the_camp(self):
        from worldseed.systems.route_planner import RegionalRoutePlan, RoutePlanner
        yard = next(lot for lot in self.plan.parcels if lot.purpose=="camp_yard")
        xs,ys = zip(*yard.cells)
        x,y = (min(xs)+max(xs))//2,(min(ys)+max(ys))//2
        routes = RoutePlanner(self.world,LivingWorldState(),None,version=4)
        line = RegionalRoutePlan("road",4,"A","B",[(-1,0),(0,0),(1,0)],
            portals=[dict(to_cell=[x-34,y]),dict(from_cell=[x+34,y])])
        routes._active_plans[line.uid] = line
        empty,_ = routes.materialize_region((0,0),{})
        self.assertIn((x,y),empty[0].polyline)
        protected,_ = routes.materialize_region((0,0),{self.town.uid:self.plan})
        self.assertTrue(protected)
        self.assertTrue(all(max(abs(px-x)-12,abs(py-y)-11)>=8
                            for px,py in protected[0].polyline))

    def test_real_roster_rotates_from_bunks_to_camp_and_ambush(self):
        sim,_ = prepared_engine(self)
        town = deepcopy(self.town)
        sim.state.settlements[town.uid] = town
        sim.state.factions[town.faction_id] = FactionState("league","League","c")
        plan = sim.settlement_physicalization
        plan._active_settlement_ids = (town.uid,)
        plan._skeletons[town.uid] = self.plan
        plan._index_skeleton(town.uid,self.plan)
        outlaws.activate(sim,town,self.plan)
        d = sim.state.frontier[town.uid]
        recruits = [sim.state.npcs[u] for u in d["roster"] if "bunk" in sim.state.npcs[u].backstory]
        self.assertEqual(len(recruits),6)
        self.assertEqual(len({(n.x,n.y) for n in recruits}),6)
        self.assertEqual(sum((n.x,n.y) in plan.ambush_paths[town.uid] for n in recruits),2)
        for n in recruits:
            p = WorldPos(n.x,n.y)
            self.assertTrue(plan.passable(p))
            slot = int(n.backstory["bunk"])
            if slot>=2:
                tent = plan.camp_tents[town.uid][slot]
                self.assertEqual(abs(n.x-tent.x)+abs(n.y-tent.y),1)
                self.assertFalse(plan.cell_at(p).road_ids)
            duties = {goal:pos for pos,goal in (frontier_raids.duty(sim,n,d,m) for m in (0,480,960))}
            self.assertEqual(set(duties),{"sleep","patrol","ambush"})
            self.assertIn(duties["sleep"],plan.camp_tents[town.uid])
            self.assertIn((duties["ambush"].x,duties["ambush"].y),plan.ambush_paths[town.uid])
        raw = sim.state.to_dict()
        self.assertEqual(validate_sim_state(raw),[])
        restored = LivingWorldState.from_dict(raw)
        self.assertEqual(restored.frontier,sim.state.frontier)
        for n in recruits:
            self.assertEqual(restored.npcs[n.uid].backstory,n.backstory)
