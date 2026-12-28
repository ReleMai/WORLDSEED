"""Connected public streets, exterior door identities and ordinary cultivated fields."""
from types import SimpleNamespace
from unittest import TestCase

from tests.test_homestead_safety import prepared_engine
from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from worldseed.persistence.validation import validate_sim_state
from worldseed.sim.commands import HarvestCommand, PlantCommand
from worldseed.systems.civics import CivicsSystem
from worldseed.systems.farm_compounds import farm_compound
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.property_intrusion import PropertySecuritySystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import LivingWorldState, SettlementState, pos_key
from worldseed.ui.farming import farm_rows, plot_report


def neighbors(p):
    x, y = p
    return {(x-1,y), (x+1,y), (x,y-1), (x,y+1)}


def reachable(start, cells):
    seen = {start}
    pending = [start]
    for p in pending:
        for q in neighbors(p) & cells - seen:
            seen.add(q)
            pending.append(q)
    return seen


class FrontageTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def site(self, archetype="agrarian", version=15):
        world, region, uid = synthetic_fixture(self.registry, archetype, 110, version=version)
        world.tile_at = lambda pos: SimpleNamespace(terrain=SimpleNamespace(passable=True))
        town = SettlementState(uid, "Fieldstead", 0, 0, 256, 256, 110, "hill", "faith", "league",
                               founding_population=110, founding_prosperity=55)
        planner = SettlementSkeletonPlanner(world)
        planner.settlements[uid] = town
        physical = SettlementPhysicalizationSystem(world,self.registry,
            SimpleNamespace(plan=lambda *a, **k:region), planner)
        physical.sync([town], (0,0), radius=0)
        return town, physical, physical.skeleton_for(uid)

    def test_connected_yards_and_real_second_doors_share_security(self):
        town, physical, site = self.site()
        self.assertEqual([], inspect_skeleton(physical.world,self.registry,site,True))
        state = LivingWorldState(settlements={town.uid:town})
        seed = physical.world.generator.world_seed
        civics = CivicsSystem(state,seed,None)
        civics.attach_settlement_physicalization(physical)
        security = PropertySecuritySystem(state,self.registry,seed,physical,civics)
        security.sync_settlement(town.uid)
        roads = {cell for road in site.roads for cell in road.polyline}
        self.assertEqual(roads, reachable(min(roads), roads))
        multi, yards = set(), set()
        for st in site.structures:
            if not st.enclosed:
                continue
            shell = physical.shell_at(WorldPos(*st.entrance))
            self.assertEqual(st.entrance, shell.entrances[0])
            self.assertEqual(shell.door_uid, shell.door_uids[0])
            props = [p for p in site.pieces if p.structure_plan_id == st.uid]
            blocked = {(p.x,p.y) for p in props if p.role in
                       {"fixture","partition","wall","tile_decor","yard_fixture","yard_fence"}}
            floor = set(st.footprint) - blocked
            if len(shell.entrances) > 1:
                multi.add(st.function)
                self.assertNotEqual(shell.door_side_at(shell.entrances[1]), shell.door_side)
            self.assertLessEqual(set(shell.entrances), reachable(st.entrance, floor))
            for point, uid in zip(shell.entrances,shell.door_uids,strict=True):
                self.assertEqual(uid, physical.door_at(WorldPos(*point)).structure_piece_uid)
                self.assertEqual(st.uid, security.door_by_id(uid).property_id)
                landing = physical.frontage_for(st.uid, uid)
                self.assertIn((landing.x,landing.y), roads & neighbors(point))
                self.assertTrue(physical.passable(landing))
            rails = {(p.x,p.y) for p in props if p.role in {"yard_gate","yard_fence"}}
            if rails:
                yards.add(st.function)
                gate = next((p.x,p.y) for p in props if p.role=="yard_gate")
                self.assertEqual(rails, reachable(gate,rails))
                self.assertIn(gate, roads)
                self.assertEqual(2, sum(bool(neighbors(q) & set(st.footprint)) for q in rails))
                self.assertEqual(shell.entrances[1][0], gate[0])
        self.assertLessEqual({"market", "barn", "inn", "smithy"}, multi)
        self.assertIn("barn", yards)

    def test_final_streets_reach_a_real_destination(self):
        _, physical, site = self.site()
        roads = {p for r in site.roads for p in r.polyline}
        anchors = set(site.plan.gateway_cells) | set(site.plan.common_cells)
        for p in site.pieces:
            if p.role in {"entrance","field_gate","pen_gate","yard_gate","town_gate"}:
                anchors.add((p.x,p.y))
        for st in site.structures:
            if st.entrance:
                anchors.add(st.entrance)
        for parcel in site.parcels:
            if parcel.purpose == "field":
                anchors.update(next(r.polyline for r in site.roads if r.uid == parcel.access_road_id))
        for p in roads:
            if len(neighbors(p) & roads) <= 1:
                self.assertTrue((neighbors(p)|{p}) & anchors, p)
        world, region, uid = synthetic_fixture(self.registry,"mining",110,version=14)
        old = SettlementSkeletonPlanner(world)
        old.settlements[uid] = SimpleNamespace(founding_population=110, founding_prosperity=55,
                                              development=[], is_capital=False)
        self.assertEqual("7cd54f81ff1873fa0c150f55a0f5c7a39d86a0ea",
                         old.plan(region,uid,110,persist=False).fingerprint)
        self.assertEqual(site.fingerprint, self.site()[2].fingerprint)

    def test_unbroken_crop_banks(self):
        for count in range(1,5):
            field = farm_compound((100,100),(-1,0),"village", count, connected=True)
            for cells in field.fields:
                self.assertEqual(set(cells), reachable(cells[0],set(cells)))
                self.assertTrue(any(neighbors(p) & set(cells) for p in field.lane))

    def test_plantings_are_paid_once_and_persist_after_reaping(self):
        town, physical, site = self.site()
        state = LivingWorldState(settlements={town.uid:town})
        town.stocks = {self.registry.crops[cid].seed_item: 12 for cid in site.plan.crop_ids}
        binder = SettlementPopulationBinder(state,self.registry,physical.world.generator.world_seed,physical)
        before = sum(town.stocks.values())
        binder.reconcile_active([town])
        self.assertTrue(town.founding_fields_sown)
        self.assertTrue(state.crops)
        self.assertEqual(before-sum(town.stocks.values()), len(state.crops))
        for plot in state.crops.values():
            self.assertEqual(physical.field_at(WorldPos(plot.x,plot.y)).crop_id,plot.crop_id)
        for p in site.pieces:
            if p.role in {"field_fence","field_gate"}:
                self.assertIsNone(physical.field_at(WorldPos(p.x,p.y)))
        from worldseed.systems.cultivation import reap
        plot = next(iter(state.crops.values()))
        plot.mature = True
        reap(state,plot,1)
        saved = state.to_dict()
        restored = LivingWorldState.from_dict(saved)
        old = restored.settlements[town.uid]
        SettlementPopulationBinder(restored,self.registry,b"test",physical).reconcile_active([old])
        self.assertEqual(saved["crops"], restored.to_dict()["crops"])
        self.assertEqual(town.stocks,old.stocks)
        saved["settlements"][town.uid]["founding_fields_sown"] = 2
        self.assertTrue(any("founding sowing" in msg for msg in validate_sim_state(saved)))
        del saved["settlements"][town.uid]["founding_fields_sown"]
        self.assertFalse(LivingWorldState.from_dict(saved).settlements[town.uid].founding_fields_sown)

    def test_player_can_use_plowed_soil_without_replacing_ground(self):
        sim, _ = prepared_engine(self)
        sim._ensure_nearby_world = lambda *args, **kwargs: None
        field = SimpleNamespace(crop_id="core:wheat", fertility=81)
        sim.settlement_physicalization.field_at = lambda pos: field
        pid = sim.player_id
        inv = sim.entities.get(pid, Inventory)
        inv.add("core:wheat_seed",1)
        pos = sim.player_pos
        key = pos_key(pos.x,pos.y,pos.z)
        before = sim.state.to_dict()
        self.assertNotIn("till", dict(farm_rows(sim)))
        self.assertIn("Village field", plot_report(sim))
        self.assertEqual(before, sim.state.to_dict())
        sim.execute(PlantCommand(pid,"core:wheat"))
        self.assertEqual(sim.world.tile_at(pos).terrain_id, "core:grass")
        self.assertEqual(0, inv.count("core:wheat_seed"))
        sim.state.crops[key].mature = True
        sim.execute(HarvestCommand(pid))
        self.assertNotIn(key,sim.state.crops)
        self.assertGreater(inv.count("core:wheat"),0)

    def test_walk_both_sides_of_same_furnished_workshop(self):
        from worldseed.core.coords import split_world
        from worldseed.sim.commands import MoveCommand
        from worldseed.systems.interiors import position_clear, segment_clear
        from worldseed.world.chunk import Chunk

        town, generated, site = self.site()
        mill = next(st for st in site.structures if st.function=="mill")
        shell = generated.shell_at(WorldPos(*mill.entrance))
        front, back = shell.door_uids
        sim, _ = prepared_engine(self,position=generated.frontage_for(mill.uid,front))
        sim._ensure_nearby_world = lambda *args, **kwargs: None
        sim.world.settlement_plan_version = 15
        sim.state.settlements[town.uid] = town
        physical = sim.settlement_physicalization
        physical.region_planner = generated.region_planner
        physical.skeleton_planner = generated.skeleton_planner
        physical.route_planner = None
        physical.sync([town], (0,0), radius=0)
        sim.property_security.sync_settlement(town.uid)
        sim.property_storage.sync_settlement(town.uid)
        for uid in shell.door_uids:
            landing = physical.frontage_for(mill.uid, uid)
            key, _, _ = split_world(landing)
            chunk = Chunk.empty(key)
            for i in range(len(chunk.terrain)):
                chunk.terrain[i] = sim.registry.terrain_index("core:grass")
            sim.world.cache.put(key,chunk)
        interior = sim.interiors

        def cross(uid):
            door = sim.property_security.door_by_id(uid)
            pos = physical.frontage_for(mill.uid,uid)
            self.assertEqual(pos, sim.player_pos)
            step = MoveCommand(sim.player_id,door.x-pos.x,door.y-pos.y)
            door.locked = True
            interior.door_open_until.clear()
            interior.approach_door(pos,.5,.5,door.x-pos.x,door.y-pos.y)
            self.assertNotIn(uid, interior.door_open_until)
            sim.execute(step)
            self.assertIsNone(interior.player_presence())
            self.assertEqual(pos, sim.player_pos)
            self.assertIn("locked",interior.enter(uid))
            door.locked = False
            interior.approach_door(pos,.5,.5,door.x-pos.x,door.y-pos.y)
            self.assertIn(uid, interior.door_open_until)
            self.assertIsNone(interior.player_presence())
            sim.execute(step)
            self.assertIn((sim.player_pos.x,sim.player_pos.y),shell.footprint)
            self.assertIsNotNone(interior.player_presence())

        cross(front)
        plan = interior.current_plan()
        self.assertTrue(plan.rooms)
        self.assertTrue(plan.furniture)
        self.assertEqual(set(shell.door_uids), set(dict(interior.exits(plan))))
        storage = {f.uid: interior.container_for_furniture(f.uid) for f in plan.furniture
                   if interior.container_for_furniture(f.uid)}
        self.assertTrue(storage)

        def walk_to_exit(uid):
            # Search only legal 180-unit cardinal player steps. Then execute
            # those real inputs without editing actor or furniture positions.
            actor = interior.player_presence()
            start = actor.x, actor.y
            exits = dict(interior.exits(plan))
            target = exits[uid]
            outward = {key: interior.current_space().threshold(key)[2:] for key in exits}
            pending, previous = [start], {start: None}
            for x,y in pending:
                if abs(x-target[0])+abs(y-target[1]) <= 500 and segment_clear(plan,(x,y),target):
                    break
                for dx,dy in ((0,1),(1,0),(-1,0),(0,-1)):
                    # An outward step within the doorway triggers walk-out.
                    if any((dx,dy) == outward[key] and abs(x-a)+abs(y-b)<=850
                           and segment_clear(plan,(x,y),(a,b)) for key,(a,b) in exits.items()):
                        continue
                    p = x+dx*180,y+dy*180
                    if p not in previous and position_clear(plan,*p) and segment_clear(plan,(x,y),p):
                        pending.append(p)
                        previous[p] = ((x,y),(dx,dy))
            else:
                self.fail("No connected walk between furnished entrances")
            at, steps = (x,y), []
            while at != start:
                at, direction = previous[at]
                steps.append(direction)
            self.assertTrue(steps)
            for direction in reversed(steps):
                interior.move_player(*direction)
                self.assertIsNotNone(interior.player_presence())
            interior.exit()
            self.assertIsNone(interior.player_presence())
            self.assertEqual(physical.frontage_for(mill.uid,uid),sim.player_pos)

        walk_to_exit(back)
        cross(back)
        self.assertIs(plan,interior.current_plan())
        for item, container in storage.items():
            self.assertIs(container,interior.container_for_furniture(item))
        walk_to_exit(front)
