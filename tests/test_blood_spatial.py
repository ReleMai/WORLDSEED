"""Local preparation must respect changes to doors, ownership, furniture and stairs."""
from array import array
from types import SimpleNamespace as Record
import sys
import unittest
from unittest.mock import Mock, patch

from tools.blood_terrain import forestry, preparation, spatial, worker
from worldseed.core.coords import WorldPos
from worldseed.systems import interior_furnishing as furnishing
from worldseed.systems.interior_state import InteriorRect
from worldseed.systems.interiors import InteriorSystem
from worldseed.systems.physicalization import PhysicalizedSettlementCell as Cell
from worldseed.systems.physicalization import SettlementPhysicalizationSystem


def _plan():
    rooms = [Record(rect=InteriorRect(-7401, -4303, 7401, 4201), uid="aisle:gallery", name="Arcade"),
             Record(rect=InteriorRect(0, -4303, 4000, 4201), uid="shop", name="Shop")]
    return Record(uid="floor", rooms=rooms, version=5, entry_x=122, entry_y=-146, walls=[],
                  stairs=[Record(rect=InteriorRect(10, -1200, 900, 1100))])


class PreparationTests(unittest.TestCase):
    def test_detached_floors_rejected_if_binding_or_door_changed(self):
        for change in ("keeper", "property", "container", "existing"):
            with self.subTest(change=change):
                entry = Record(uid="d", x=2, y=-7, z=0, owner_uid="m")
                building = Record(uid="shop", name="House")
                floor = Record(uid="interior:shop")
                store = Record(uid="chest", profile_id="box", interior_furniture_uid="", owner="m",
                               interior_space_id=floor.uid)
                state = Record(interiors={}, interior_actors={}, containers={"address": store})
                sim = Record(state=state)
                sim.interiors = InteriorSystem(sim)
                args = building, entry, [], [], None
                signature = preparation._signature(*args, preparation._stores(state, floor.uid))
                cache = {"shop": (signature, ([floor], {"chest": "new"}))}
                stats = {"adopted_rooms": 0}
                with (patch.object(preparation, "_prepare", return_value=cache),
                      patch.object(sim.interiors, "_new_floors", return_value=[]) as reference,
                      preparation.prepared_rooms(sim, [object()], stats)):
                    if change == "keeper":
                        entry.owner_uid = "n"
                    elif change == "property":
                        building.name = "Workshop"
                    elif change == "container":
                        store.owner = "player"
                    else:
                        state.interiors[floor.uid + ":floor:1"] = Record()
                    self.assertEqual(sim.interiors._new_floors(*args), [])
                    reference.assert_called_once_with(*args)
                self.assertFalse(store.interior_furniture_uid)
                self.assertNotIn(floor.uid, state.interiors)
                self.assertFalse(stats["adopted_rooms"])

    def test_replaced_drainage_and_terrain_edits_invalidate_logging_snapshot(self):
        projection = forestry.LoggingTerrain()
        hydro = Mock()
        generator = Record(hydrology=hydro)
        projection.domains[(1, 2)] = hydro.cached_domain(1, 2)
        self.assertTrue(projection.valid(generator))
        hydro.cached_domain.return_value = object()
        self.assertFalse(projection.valid(generator))
        projection.revision = 1
        projection.raw[(1, 1, "grass", "summer")] = None
        with projection.placements(Record(world=Record(revision=2)), verify=True):
            pass  # Must not attempt to patch an invalidated resource reader.

    def test_worker_failure_restores_exact_protected_aprons(self):
        plan, client = _plan(), Mock()
        original = furnishing._protected_routes
        expected = original(plan)
        client.simulation.side_effect = EOFError()
        with spatial.spatial_batches(Record(), client) as stats:
            self.assertEqual(furnishing._protected_routes(plan), expected)
        self.assertIs(furnishing._protected_routes, original)
        self.assertEqual((stats["errors"], stats["fallback"]), (1, 1))

    @unittest.skipUnless(sys.platform == "win32" and worker.LIBRARY.is_file(), "local Blood build required")
    def test_native_room_and_property_geometry(self):
        plan = _plan()
        raised = Record(category="decoration", tags=(), passable=True)
        physical = SettlementPhysicalizationSystem(None, Record(settlement_pieces={"lamp": raised}), None, None)
        physical._cells[-16, -16] = Cell(-16, -16, "town", structure_piece_id="lamp")
        physical._cells[-17, -16] = Cell(-17, -16, "town", structure_piece_role="yard_gate")
        physical._cells[-9, -4] = Cell(-9, -4, "town", fixture_piece_uid="live", fixture_piece_id="lamp")
        physical._cells[-8, -5] = Cell(-8, -5, "town", road_ids=("r",))
        physical._crossing_cells[-1, -3] = "ford"
        with worker.terrain_worker() as client, spatial.spatial_batches(Record(), client, verify=True) as stats:
            first = furnishing._protected_routes(plan)
            plan.walls.append(InteriorRect(-1, -2203, 3, 3))
            self.assertEqual(len(furnishing._protected_routes(plan)), len(first)-2)
            plan.stairs.clear()
            self.assertEqual(len(furnishing._protected_routes(plan)), len(first)-3)
            self.assertEqual(stats["verified"], 3)
            masks, _ = client.simulation("ws_spatial_v1", array("i", [0]),
                                         spatial._plan_rows(physical, -16, -16), 256)
            for index, flags in enumerate(masks):
                point = WorldPos(index % 16 - 16, index // 16 - 16)
                self.assertEqual(physical.passable(point), not flags & 4)
                self.assertEqual(physical.clears_natural_feature(point), bool(flags & 1))
                self.assertEqual(bool(flags & 64), (point.x, point.y) in {(-9, -4), (-1, -3)})
