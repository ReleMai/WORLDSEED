import unittest
from unittest.mock import patch
from dataclasses import replace
from math import floor
from types import SimpleNamespace as Row

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.persistence.validation import validate_sim_state
from worldseed.systems.building_shells import shell_from_plan
from worldseed.systems.furniture_storage import storage_function
from worldseed.systems.ground_floor import floor_space
from worldseed.systems.interior_access import approaches_clear
from worldseed.systems.interior_expansion import floor_voids
from worldseed.systems.interior_floors import prepare_floors
from worldseed.systems.interior_furnishing import furnish_plan, furniture_base_piece
from worldseed.systems.interior_refit import refit_unoccupied
from worldseed.systems.interior_state import InteriorActor, InteriorPlan, InteriorPile, InteriorRect
from worldseed.systems.interior_templates import profile_for
from worldseed.systems.interior_visibility import visible_floor_rects
from worldseed.systems.interiors import (
    InteriorSystem, build_interior, exit_reachable, placement_clear, position_clear,
)
from worldseed.world.regional_plan import StructurePlanState
from worldseed.systems.state import LivingWorldState


def fixture(function="outskirt_camp", form="chamfered_cottage"):
    cells = [(x, y) for y in range(5) for x in range(7)
             if not (form == "chamfered_cottage" and x in (0, 6) and y in (0, 4))
             and not (form == "l_house" and x > 4 and y < 2)]
    building = StructurePlanState("building:test", "settlement:test", "core:house", function,
                                  footprint=cells, entrance=(1, 4), enclosed=True, building_form=form)
    door = Row(uid="door:test", property_id=building.uid, structure_plan_id=building.uid,
               role="entrance", x=1, y=4, z=0, owner_uid="settlement:test")
    return building, door, shell_from_plan(building, "settlement:test", [door])


def simulation(shell):
    return Row(world=Row(settlement_plan_version=15),
               settlement_physicalization=Row(shell_for_building=lambda uid: shell))


class RoomTests(unittest.TestCase):
    def test_chamfers_wings_and_street_cells_share_the_physical_footprint(self):
        for form, bays, voids in (("chamfered_cottage", 2, 4), ("l_house", 1, 1), ("cottage", 0, 0)):
            with self.subTest(form=form):
                building, door, shell = fixture(form=form)
                old = build_interior(building, door)
                plan = build_interior(building, door, shell=shell)
                self.assertGreater(plan.width, old.width)
                self.assertGreater(plan.height, old.height)
                self.assertEqual(plan.version, 5)
                self.assertEqual(len(plan.rooms), len(old.rooms) + bays)
                self.assertEqual(len(floor_voids(plan)), voids)
                space = floor_space(simulation(shell), plan)
                self.assertEqual(tuple(map(floor, space.world(plan.entry_x, plan.entry_y))), shell.entrance)
                for rect in floor_voids(plan):
                    x, y = rect.x + 700, rect.y + 700
                    self.assertNotIn(tuple(map(floor, space.world(x, y))), shell.footprint)
                    self.assertFalse(position_clear(plan, x, y))
                    self.assertFalse(placement_clear(plan, InteriorRect(x, y, 400, 400)))
                for x in range(190, plan.width, 350):
                    for y in range(190, plan.height, 350):
                        if position_clear(plan, x, y):
                            self.assertIn(tuple(map(floor, space.world(x, y))), shell.footprint)

    def test_bays_are_functional_and_hidden_corners_never_become_visible(self):
        building, door, shell = fixture()
        plan = build_interior(building, door, shell=shell)
        furnish_plan(plan)
        snapshot = plan.to_dict()
        for room in plan.rooms:
            r = room.rect
            x, y = r.x+r.w//2, r.y+r.h//2
            self.assertTrue(exit_reachable(plan, x, y))
            if ":wing:" in room.uid:
                storage = [f for f in plan.furniture if r.contains(f.x, f.y) and storage_function(f.piece_id)]
                self.assertTrue(storage)
                for obj in storage:
                    self.assertIsNotNone(InteriorSystem.fixture_use_position(plan, obj))
                for a, b, c, d in visible_floor_rects(plan, x, y, 720, 1.0):
                    self.assertFalse(any(InteriorRect(a, b, c-a, d-b).overlaps(v) for v in floor_voids(plan)))
        self.assertEqual(plan.to_dict(), snapshot)
        self.assertEqual(InteriorPlan.from_dict(snapshot), plan)

    def test_workshop_projects_real_station_once_regardless_of_order(self):
        building, door, shell = fixture("smithy", "l_house")
        pieces = [Row(role="fixture", piece_id="core:forge_piece", uid="source:forge"),
                  Row(role="fixture", piece_id="core:house_chest_piece", uid="source:chest")]
        plan = build_interior(building, door, pieces=pieces, shell=shell)
        other = build_interior(building, door, pieces=reversed(pieces), shell=shell)
        self.assertEqual(plan, other)
        furnish_plan(plan)
        bay = next(r for r in plan.rooms if r.name == "Side workshop")
        forge, = [f for f in plan.furniture if f.source_uid == "source:forge"]
        self.assertEqual([f for f in plan.furniture if furniture_base_piece(f.piece_id) == "core:forge_piece"], [forge])
        for fixture_name in ("smelter", "ingot_mold", "anvil", "quench_trough"):
            piece_id = "core:" + fixture_name + "_piece"
            self.assertEqual(sum(f.piece_id == piece_id for f in plan.furniture), 1)
        self.assertTrue(bay.rect.contains(forge.x, forge.y))
        self.assertIsNotNone(InteriorSystem.fixture_use_position(plan, forge))
        self.assertTrue(approaches_clear(plan))

    def test_furnished_legacy_smithy_keeps_source_and_gets_only_missing_stations(self):
        building, door, shell = fixture("smithy", "chamfered_cottage")
        pieces = [Row(role="fixture", piece_id="core:forge_piece", uid="source:forge"),
                  Row(role="fixture", piece_id="core:house_chest_piece", uid="source:chest")]
        with patch("worldseed.systems.trade_interiors.programs", return_value={}):
            plan = build_interior(building, door, pieces=pieces, shell=shell)
            furnish_plan(plan)
            plan.furnishing_version = 2
        saved = InteriorPlan.from_dict(plan.to_dict())
        self.assertEqual(furnish_plan(saved), 4)
        self.assertEqual(saved.furniture[:len(plan.furniture)], plan.furniture)
        self.assertEqual({f.piece_id for f in saved.furniture[-4:]}, {
            "core:smelter_piece", "core:ingot_mold_piece", "core:anvil_piece", "core:quench_trough_piece"})
        self.assertTrue(approaches_clear(saved))
        self.assertEqual(furnish_plan(saved), 0)

    def test_tables_have_seats_at_perimeter_and_clear_room_centres(self):
        building, door, shell = fixture()
        plan = build_interior(building, door, shell=shell)
        furnish_plan(plan)
        tables = [f for f in plan.furniture if furniture_base_piece(f.piece_id).endswith("_table_piece")]
        self.assertTrue(tables)
        for table in tables:
            room = next(r.rect for r in plan.rooms if r.rect.contains(table.x, table.y))
            self.assertLessEqual(min(table.y-room.y, room.y+room.h-table.y-table.h), 450)
            self.assertTrue(any(room.contains(f.x, f.y) and "chair" in f.piece_id for f in plan.furniture))
        self.assertTrue(approaches_clear(plan))
        for r in plan.rooms:
            self.assertTrue(position_clear(plan, r.rect.x+r.rect.w//2, r.rect.y+r.rect.h-400))

    def test_stairs_and_upper_floors_share_the_same_outline(self):
        building, door, shell = fixture("residence", "l_house")
        ground = build_interior(building, door, shell=shell)
        floors = prepare_floors(Row(state=Row(interiors={})), ground, building, profile_for(building), new_ground=True)
        self.assertEqual(len(floors), 2)
        for plan in floors:
            furnish_plan(plan)
            self.assertTrue(approaches_clear(plan))
            self.assertEqual(floor_voids(plan), floor_voids(ground))
            self.assertTrue(plan.stairs)

    def test_safe_refit_keeps_ids_and_never_rearranges_manual_edits(self):
        building, door, shell = fixture()
        old = build_interior(building, door)
        furnish_plan(old)
        old.furnishing_version = 2
        old.explored_cells = [120, 121, 122]
        snapshot = old.to_dict()
        profile = profile_for(building)
        new = refit_unoccupied(old, shell, profile, None)
        self.assertIsNotNone(new)
        self.assertEqual(old.to_dict(), snapshot)
        self.assertTrue(new.explored_cells or new.explored_detail)
        self.assertTrue({(f.uid, f.piece_id, f.source_uid) for f in old.furniture}
                        <= {(f.uid, f.piece_id, f.source_uid) for f in new.furniture})
        for protected in (new, replace(old, owner_uid="player"), replace(old, version=3),
                          replace(old, piles=[InteriorPile("drop", 800, 800)]),
                          replace(old, furniture=[replace(old.furniture[0], x=950)])):
            self.assertIsNone(refit_unoccupied(protected, shell, profile, None))

    def test_only_empty_player_entry_can_refit_and_preserves_bound_goods(self):
        building, door, shell = fixture()
        old = build_interior(building, door)
        sim = simulation(shell)
        sim.registry = ContentRegistry.load(DATA_DIR)
        sim.state = LivingWorldState(interiors={old.uid: old})
        sim.settlement_physicalization.structure_by_id = lambda uid: building
        sim.settlement_physicalization.shell_at = lambda pos: shell
        sim.settlement_physicalization.register_interior = lambda plan: None
        system = InteriorSystem(sim)
        self.assertIs(system._prepare(door), old)
        cabinet = next(iter(sim.state.containers.values()))
        cabinet.items["core:wood"] = 2
        fixture_id = cabinet.interior_furniture_uid
        system._put_actor("resident", InteriorActor(old.uid, old.entry_x, old.entry_y))
        self.assertIs(system._prepare(door, player_entry=True), old)
        system._remove_actor("resident")
        sim.state.properties[building.uid] = Row(owner_uid="player")
        self.assertIs(system._prepare(door, player_entry=True), old)
        sim.state.properties.clear()
        new = system._prepare(door, player_entry=True)
        self.assertEqual(new.version, 5)
        self.assertIs(system._prepare(door, player_entry=True), new)
        self.assertIs(system._storage_by_space[new.uid][fixture_id], cabinet)
        self.assertEqual(cabinet.items, {"core:wood": 2})
        self.assertEqual(sum(c.items.get("core:wood", 0) for c in sim.state.containers.values()), 2)
        raw = sim.state.to_dict()
        self.assertEqual(LivingWorldState.from_dict(raw).interiors[old.uid], new)
        raw["interiors"][new.uid]["rooms"][-1]["rect"]["w"] -= 1
        self.assertTrue(any("invalid interior side room" in issue for issue in validate_sim_state(raw)))
