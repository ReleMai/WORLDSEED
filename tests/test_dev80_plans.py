"""Founding profiles, circulation, public access and legacy layout pins."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR, SETTLEMENT_PLAN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.civics import CivicsSystem
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem, PropertyStorageSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState


class DistrictPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def site(self, size=110, wealth=35, archetype="forest", capital=False):
        world, region, uid = synthetic_fixture(self.registry, archetype, size, version=13)
        world.tile_at = lambda pos: SimpleNamespace(terrain=SimpleNamespace(passable=True))
        state = LivingWorldState()
        town = SettlementState(uid, "Silverford", 0, 0, 256, 256, size, "culture:test", "faith", "league")
        town.founding_population = size
        town.founding_prosperity = wealth
        town.is_capital = capital
        state.settlements[uid] = town
        planner = SettlementSkeletonPlanner(world)
        planner.settlements = state.settlements
        return world, region, state, town, planner

    def test_scale_and_wealth_change_real_buildings(self):
        def plan(size, wealth):
            world, region, _, town, planner = self.site(size, wealth)
            base = planner.plan(region, town.uid, size)
            self.assertEqual([], inspect_skeleton(world, self.registry, base, True))
            return base

        hamlet = plan(14, 14)
        poor = plan(110, 25)
        rich = plan(110, 85)
        self.assertLess(len(hamlet.structures), len(poor.structures))
        self.assertFalse(any(p.role == "town_wall" for p in hamlet.pieces))
        self.assertTrue(any(p.piece_id == "core:town_palisade" for p in poor.pieces))
        self.assertTrue(any(p.piece_id == "core:town_rampart" for p in rich.pieces))
        self.assertFalse(any(s.function == "school" for s in poor.structures))
        self.assertTrue(any(s.function == "school" for s in rich.structures))
        def masonry(s):
            return sum(p.role == "wall" and "stone" in p.piece_id for p in s.pieces)
        self.assertGreater(masonry(rich), masonry(poor))
        self.assertEqual(poor.plan.resource_specializations, rich.plan.resource_specializations)

    def test_capital_has_connected_quarters_and_usable_equipment(self):
        world, region, _, town, planner = self.site(520, 90, "mining", True)
        links = (dict(route_id="route:north",direction="north",portal_cell=(256,0)),
                 dict(route_id="route:west",direction="west",portal_cell=(0,260)))
        s = planner.plan(region,town.uid,town.population,route_links=links)
        self.assertEqual([], inspect_skeleton(world,self.registry,s,True))
        self.assertGreaterEqual(s.plan.housing_capacity,town.population)
        self.assertEqual({"route:north","route:west"},{r.route_id for r in s.roads if r.route_id})
        self.assertTrue(any(r.road_class=="alley" for r in s.roads))
        self.assertTrue(any(r.surface=="cobble" and r.width==2 for r in s.roads))
        ids = {p.piece_id for p in s.pieces}
        for piece in ("town_rampart","town_gate_stone","training_dummy","archery_target","street_lantern"):
            self.assertIn("core:"+piece,ids)
        sites = {st.function: st for st in s.structures}
        self.assertTrue({"bakery","weavery","brewery","smithy","pottery","mason_yard"} <= sites.keys())
        self.assertTrue({"smith","baker","weaver","potter","mason"} <= s.plan.workplace_capacity.keys())
        def distance(a,b):
            return abs(a[0]-b[0])+abs(a[1]-b[1])
        watch = sites["watchhouse"].entrance
        self.assertLess(distance(watch,sites["training_yard"].entrance),
                        distance(watch,sites["smithy"].entrance))
        self.assertLess(min(distance(st.entrance,sites["market"].entrance) for st in s.structures
                            if st.function=="residence"), 32)

    def test_gates_and_drill_ground_are_public_and_guarded(self):
        world, region, state, town, planner = self.site()
        physical = SettlementPhysicalizationSystem(world,self.registry,
            SimpleNamespace(plan=lambda *a, **k:region),planner)
        physical.sync([town],(0,0),radius=0)
        base = physical.skeleton_for(town.uid)
        public = {s.uid for s in base.structures if s.function in {"town_wall","street_lighting","training_yard"}}
        self.assertEqual(len(public),3)
        seed = world.generator.world_seed
        for role in ("guard","merchant","smith"):
            state.npcs[role] = NPCState(role,role,29,role,[],256,256,0,town.uid,town.faction_id)
        binder = SettlementPopulationBinder(state,self.registry,seed,physical)
        binder.bind_settlement(town)
        self.assertTrue(all(n.home_id and n.workplace_id for n in state.npcs.values()))
        self.assertFalse(public & {key for n in state.npcs.values() for key in (n.home_id,n.workplace_id)})
        civics = CivicsSystem(state,seed,None)
        civics.attach_settlement_physicalization(physical)
        security = PropertySecuritySystem(state,self.registry,seed,physical,civics)
        security.sync_settlement(town.uid)
        storage = PropertyStorageSystem(state,self.registry,seed,physical,civics)
        storage.sync_settlement(town.uid)
        self.assertFalse(public & state.properties.keys())
        self.assertFalse(public & town.property_owners.keys())
        self.assertFalse(public & {door.property_id for door in state.door_security.values()})
        self.assertFalse(public & {c.property_id for c in state.containers.values()})
        posts = [p for p in base.pieces if p.role=="town_gate"]
        self.assertGreaterEqual(len(posts),2)
        for p in posts:
            pos = WorldPos(p.x,p.y)
            self.assertTrue(physical.cell_at(pos).road_ids)
            self.assertTrue(physical.passable(pos))
            self.assertFalse(physical.blocks_sight(pos))
            self.assertFalse(security.blocks_player(pos))
            self.assertEqual([],security.note_player_step(pos.moved(1,0),pos,600,None))
        for p in base.pieces:
            pos = WorldPos(p.x,p.y)
            if p.role in {"town_wall","street_light","training_fixture"}:
                self.assertFalse(physical.cell_at(pos).road_ids)
                self.assertFalse(physical.passable(pos))
            if p.role=="town_wall":
                self.assertTrue(physical.blocks_sight(pos))
            if p.role=="floor" and p.structure_plan_id in public and not physical.cell_at(pos).fixture_piece_id:
                self.assertTrue(physical.passable(pos))
                self.assertFalse(security.blocks_player(pos))

    def test_isolated_shore_gateway_binds_an_actual_reachable_road(self):
        world, region, state, town, planner = self.site(40,42,"fishing")
        environment = world.environment_at
        def coastal(pos):
            env = environment(pos)
            if 280 <= pos.x <= 296:
                return SimpleNamespace(**{**vars(env), "open_water": True})
            return env
        world.environment_at = coastal
        links = [dict(route_id="route:bay",direction="east",portal_cell=(511,256))]
        base = planner.plan(region,town.uid,40,route_links=links)
        road = next(r for r in base.roads if r.route_id=="route:bay")
        self.assertIn(road.polyline[-1],base.plan.gateway_cells)
        self.assertTrue(all(x < 280 for x,y in road.polyline))
        self.assertEqual([],inspect_skeleton(world,self.registry,base))

    def test_regeneration_uses_founding_values_and_respects_v12(self):
        world,region,state,town,planner = self.site(110,46,"mining")
        base = planner.plan(region,town.uid,town.population)
        self.assertEqual(SETTLEMENT_PLAN_VERSION,23)
        town.population, town.wealth = 490, 8000
        fresh = SettlementSkeletonPlanner(world)
        fresh.settlements = state.settlements
        with patch.object(fresh,"_generate",side_effect=AssertionError("ran generator")):
            loaded = fresh.plan(region,town.uid,town.population)
            self.assertEqual(base.fingerprint,loaded.fingerprint)
        world.delta_source.rows.clear()
        rebuilt = fresh.plan(region,town.uid,town.population,refresh=True)
        self.assertEqual(base.fingerprint,rebuilt.fingerprint)
        legacy = SettlementSkeletonPlanner(world,12).plan(region,town.uid,110)
        self.assertEqual("20c48b7773f60fa4b5be373b350f7e5fc6421397",legacy.fingerprint)
        self.assertFalse(any(p.role in {"town_gate","town_wall","street_light"} for p in legacy.pieces))
