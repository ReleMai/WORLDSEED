import unittest
from types import SimpleNamespace

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.ai import NPCSystem
from worldseed.systems.physicalization import SettlementPhysicalizationSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.state import LivingWorldState, NPCState, SettlementState
from worldseed.world.region_blocks import RegionBlockPlan, RegionRoadExit


class SettlementPopulationBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def _fixture(self, version=None):
        class Cache:
            def load_generated_settlement_plan(self, *_):
                return None
            def store_generated_settlement_plan(self, *_):
                pass
            def commit_generated(self):
                pass

        env = SimpleNamespace(
            open_water=False,
            slope=5,
            flood_risk=4,
            wetness=40,
            soil_fertility=76,
            farmland=82,
            resources=SimpleNamespace(stone=80, timber=58, freshwater=55),
            resource_opportunity=66,
        )
        world = SimpleNamespace(
            generator=SimpleNamespace(world_seed=b"population-binding-test"),
            delta_source=Cache(),
            registry=self.registry,
            environment_at=lambda pos: env,
        )
        region = RegionBlockPlan(
            uid="binding-region",
            region_x=0,
            region_y=0,
            version=1,
            dominant_biome="grassland",
            biome_mix={"grassland": 25},
            mean_elevation=1,
            mean_moisture=1,
            mean_temperature=1,
            relief=1,
            settlement_present=True,
            settlement_anchor=(180, 180),
            settlement_score=85,
            settlement_archetype="mining",
            control_potential="settled",
            roads=(
                RegionRoadExit("north", 180, "road"),
                RegionRoadExit("east", 180, "road"),
            ),
        )
        region_planner = SimpleNamespace(plan=lambda rx, ry, persist=True: region)
        skeleton_planner = SettlementSkeletonPlanner(world, version=version)
        physical = SettlementPhysicalizationSystem(
            world, self.registry, region_planner, skeleton_planner
        )
        settlement = SettlementState(
            uid="settlement:binding",
            name="Binding Test",
            region_x=0,
            region_y=0,
            x=180,
            y=180,
            population=95,
            culture_id="culture:test",
            religion_id="religion:test",
            faction_id="faction:test",
        )
        state = LivingWorldState()
        state.settlements[settlement.uid] = settlement
        occupations = ("smith", "miner", "farmer", "herder", "carpenter", "guard")
        for i, occupation in enumerate(occupations):
            npc = NPCState(
                uid=f"npc:binding:{i}",
                name=f"NPC {i}",
                age=30 + i,
                occupation=occupation,
                traits=["patient", "kind"],
                x=180,
                y=180,
                z=0,
                settlement_id=settlement.uid,
                faction_id=settlement.faction_id,
            )
            state.npcs[npc.uid] = npc
        first = state.npcs["npc:binding:0"]
        first.home_id = f"{settlement.uid}:house:0"
        first.workplace_id = f"{settlement.uid}:smith:0"
        physical.sync([settlement], (0, 0), radius=0)
        binder = SettlementPopulationBinder(
            state, self.registry, world.generator.world_seed, physical
        )
        return state, settlement, physical, binder

    def test_arrivals_leave_landings_clear_in_either_roster_order_and_preserve_v20(self):
        def arrivals(version, reverse=False):
            state, town, physical, binder = self._fixture(version)
            if reverse:
                state.npcs = dict(reversed(list(state.npcs.items())))
            binder.bind_settlement(town)
            results = {}
            for n in state.npcs.values():
                porch = physical.frontage_for(n.home_id)
                pos = WorldPos(n.x, n.y, n.z)
                if version == 20:
                    self.assertEqual(pos, porch)
                else:
                    self.assertEqual(1, abs(pos.x-porch.x) + abs(pos.y-porch.y))
                    self.assertTrue(physical.cell_at(pos).road_ids)
                    self.assertTrue(physical.passable(pos))
                results[n.uid] = n.home_id, pos
            self.assertEqual(len(results), len({point for _,point in results.values()}))
            return results

        self.assertEqual(arrivals(21), arrivals(21, reverse=True))
        arrivals(20)

    def test_first_shift_still_stages_working_farmer_on_activation(self):
        state, town, physical, binder = self._fixture(21)
        binder.bind_settlement(town, activation=True)
        farmer = next(n for n in state.npcs.values() if n.occupation == "farmer")
        self.assertIsNotNone(physical.field_at(WorldPos(farmer.x, farmer.y, farmer.z)))

    def test_representatives_bind_to_real_homes_rooms_beds_and_parcels(self):
        state, settlement, physical, binder = self._fixture()
        stats = binder.bind_settlement(settlement)
        skeleton = physical.skeleton_for(settlement.uid)
        self.assertEqual(stats.npcs, 6)
        self.assertEqual(stats.homeless, 0)
        self.assertEqual(stats.homes_bound, 6)
        self.assertEqual(len({n.home_id for n in state.npcs.values()}), 6)

        structures = {row.uid: row for row in skeleton.structures}
        rooms = {row.uid: row for row in skeleton.rooms}
        pieces = {row.uid: row for row in skeleton.pieces}
        parcels = {row.uid: row for row in skeleton.parcels}
        for npc in state.npcs.values():
            self.assertIn(npc.home_id, structures)
            self.assertIn(
                structures[npc.home_id].function,
                {"residence", "inn", "barracks", "outskirt_camp"},
            )
            self.assertIn(npc.home_room_id, rooms)
            self.assertEqual(rooms[npc.home_room_id].structure_plan_id, npc.home_id)
            self.assertIn(npc.bed_fixture_id, pieces)
            bed = self.registry.settlement_pieces[pieces[npc.bed_fixture_id].piece_id]
            self.assertIn("bed", bed.tags)
            if structures[npc.home_id].function == "residence":
                self.assertEqual(npc.property_id, npc.home_id)
                self.assertEqual(settlement.property_owners[npc.home_id], npc.uid)
            else:
                self.assertFalse(npc.property_id)
            self.assertTrue(any(npc.home_id in parcel.structure_ids for parcel in parcels.values()))
            if structures[npc.home_id].enclosed:
                # Home/bed identity remains authoritative, but exterior
                # actors wait on usable frontage until a portal entry.
                frontage=physical.frontage_for(npc.home_id)
                self.assertIsNotNone(frontage)
                self.assertLessEqual(abs(npc.x-frontage.x)+abs(npc.y-frontage.y),1)
                self.assertNotIn((npc.x,npc.y),set(structures[npc.home_id].footprint))
            else:
                self.assertIn((npc.x,npc.y),set(rooms[npc.home_room_id].cells))
            self.assertTrue(physical.passable(WorldPos(npc.x, npc.y, 0), True))

    def test_activation_rescues_legacy_shell_anchors_but_preserves_indoor_actors(self):
        from worldseed.systems.interior_state import InteriorActor
        state,settlement,physical,binder=self._fixture()
        binder.bind_settlement(settlement)
        residents=sorted(state.npcs.values(),key=lambda n:n.uid)
        outside,inside=residents[:2]
        old_bindings={n.uid:(n.home_id,n.home_room_id,n.bed_fixture_id) for n in residents}
        for npc in (outside,inside):
            structure=physical.structure_by_id(npc.home_id)
            npc.x,npc.y=structure.entrance
            self.assertTrue(physical.shell_blocks(WorldPos(npc.x,npc.y,0)))
        inside_anchor=(inside.x,inside.y,inside.z)
        state.interior_actors[inside.uid]=InteriorActor("interior:"+inside.home_id,2500,3500)
        binder.bind_settlement(settlement)
        self.assertFalse(physical.shell_blocks(WorldPos(outside.x,outside.y,outside.z)))
        self.assertTrue(physical.passable(WorldPos(outside.x,outside.y,outside.z),True))
        self.assertEqual((inside.x,inside.y,inside.z),inside_anchor)
        self.assertEqual(state.interior_actors[inside.uid].space_id,"interior:"+inside.home_id)
        self.assertEqual(old_bindings,{n.uid:(n.home_id,n.home_room_id,n.bed_fixture_id) for n in residents})

    def test_work_bindings_match_existing_physical_workplaces(self):
        state, settlement, physical, binder = self._fixture()
        stats = binder.bind_settlement(settlement)
        skeleton = physical.skeleton_for(settlement.uid)
        structures = {row.uid: row for row in skeleton.structures}
        rooms = {row.uid: row for row in skeleton.rooms}
        by_occ = {npc.occupation: npc for npc in state.npcs.values()}

        smith = by_occ["smith"]
        self.assertTrue(smith.workplace_id)
        self.assertEqual(structures[smith.workplace_id].function, "smithy")
        self.assertIn(smith.work_room_id, rooms)
        self.assertEqual(rooms[smith.work_room_id].structure_plan_id, smith.workplace_id)

        miner = by_occ["miner"]
        self.assertTrue(miner.workplace_id)
        self.assertEqual(structures[miner.workplace_id].function, "mine_site")
        self.assertTrue(structures[miner.workplace_id].enclosed)
        self.assertIn(miner.work_room_id, rooms)
        self.assertEqual(rooms[miner.work_room_id].structure_plan_id, miner.workplace_id)

        expected={"farmer":{"farm_field","mill","barn"},"herder":{"animal_pen","barn"}}
        for occupation in ("farmer", "herder"):
            npc = by_occ[occupation]
            self.assertTrue(npc.workplace_id)
            self.assertIn(structures[npc.workplace_id].function, expected[occupation])
        self.assertGreaterEqual(stats.workplaces_bound, 4)

    def test_binding_is_idempotent_and_does_not_teleport_valid_residents(self):
        state, settlement, physical, binder = self._fixture()
        first = binder.bind_settlement(settlement)
        snapshot = {
            npc.uid: (
                npc.home_id,
                npc.home_room_id,
                npc.bed_fixture_id,
                npc.workplace_id,
                npc.work_room_id,
                npc.property_id,
                npc.x,
                npc.y,
            )
            for npc in state.npcs.values()
        }
        second = binder.bind_settlement(settlement)
        after = {
            npc.uid: (
                npc.home_id,
                npc.home_room_id,
                npc.bed_fixture_id,
                npc.workplace_id,
                npc.work_room_id,
                npc.property_id,
                npc.x,
                npc.y,
            )
            for npc in state.npcs.values()
        }
        self.assertEqual(snapshot, after)
        self.assertGreater(first.repositioned, 0)
        self.assertEqual(second.repositioned, 0)

    def test_npc_ai_uses_bound_home_and_workplace_destinations(self):
        state, settlement, physical, binder = self._fixture()
        binder.bind_settlement(settlement)
        npc = next(row for row in state.npcs.values() if row.occupation == "smith")
        ai = NPCSystem(
            state,
            b"population-binding-test",
            SimpleNamespace(),
            world=None,
            building=None,
            lod=None,
        )
        ai.attach_settlement_population(physical, binder)

        npc.hunger = npc.thirst = npc.rest = 0
        npc.goal_score = 0
        npc.tasks = []
        ai._choose_goal_and_plan(npc, settlement, 600)
        self.assertEqual(npc.goal, "work")
        work = physical.destination_for(npc.workplace_id, npc.work_room_id)
        self.assertEqual((npc.tasks[0]["x"], npc.tasks[0]["y"]), (work.x, work.y))

        npc.rest = 100
        npc.goal_score = 0
        npc.tasks = []
        ai._choose_goal_and_plan(npc, settlement, 660)
        self.assertEqual(npc.goal, "rest")
        home = physical.destination_for(npc.home_id, npc.home_room_id)
        self.assertEqual((npc.tasks[0]["x"], npc.tasks[0]["y"]), (home.x, home.y))


if __name__ == "__main__":
    unittest.main()
