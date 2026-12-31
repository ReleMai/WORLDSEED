"""Preparation, authority, scale and observation of the new public furnishings."""
from types import SimpleNamespace
from unittest import TestCase, skipIf

try:
    import pygame as pg
except ImportError:
    pg = None

from worldseed.config import DATA_DIR
from worldseed.content.registry import ContentRegistry
from worldseed.presentation.fixture_art import fixture_kind, fixture_source
from worldseed.presentation.furniture_art import furniture_plate
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.road_edges import surface
from worldseed.presentation.visuals import VisualRegistry
from worldseed.systems.building_shells import shell_from_plan
from worldseed.systems.furniture_storage import materialize_storage, storage_function
from worldseed.systems.interior_access import approaches_clear
from worldseed.systems.interior_floors import prepare_floors
from worldseed.systems.interior_furnishing import furnish_plan, furnishing_catalog, is_bed_piece
from worldseed.systems.interior_state import InteriorPlan
from worldseed.systems.interior_templates import profile_for
from worldseed.systems.interiors import build_interior, InteriorSystem, position_clear
from worldseed.systems.state import LivingWorldState
from worldseed.ui.interior_view import _furniture_sprite
from worldseed.world.regional_plan import StructurePlanState

FITTINGS = {
    "inn": ["tavern_counter", "feast_table", "dice_table", "keg_cradle"],
    "fishery": ["buoy_rack"], "shipyard": ["rope_winch", "buoy_rack"],
    "barn": ["hay_manger"], "shrine": ["votive_altar"],
    "prison": ["straw_pallet", "straw_pallet"], "stockade": ["straw_pallet", "straw_pallet"],
}
PUBLIC = {"core:" + k + "_piece" for names in FITTINGS.values() for k in names}


class PublicFurnishingsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def floors(self, kind, form="cottage"):
        footprint = [(x, y) for y in range(5) for x in range(7)
                     if not (form == "l_house" and x > 4 and y < 2)]
        building = StructurePlanState("building:test", "settlement:test", "core:house", kind,
                                      footprint=footprint, entrance=(1, 4), enclosed=True, building_form=form)
        door = SimpleNamespace(uid="door:test", property_id=building.uid, structure_plan_id=building.uid,
                               role="entrance", x=1, y=4, z=0, owner_uid="settlement:test")
        shell = shell_from_plan(building, "settlement:test", [door])
        ground = build_interior(building, door, shell=shell)
        floors = prepare_floors(SimpleNamespace(state=LivingWorldState()), ground, building,
                                profile_for(building), new_ground=True)
        for floor in floors:
            furnish_plan(floor, self.registry)
        return floors

    def test_new_public_fittings_have_real_clear_approaches_and_do_not_mint_beds(self):
        for kind, expected in FITTINGS.items():
            for form in ("cottage", "l_house"):
                with self.subTest(kind=kind, form=form):
                    ground, *upper = self.floors(kind, form)
                    pieces = [f for f in ground.furniture if f.piece_id in PUBLIC]
                    self.assertCountEqual([fixture_kind(f.piece_id) for f in pieces], expected)
                    self.assertTrue(approaches_clear(ground))
                    if kind == "inn" and form == "cottage":
                        slots = {f.uid.split(":")[-1] for f in ground.furniture}
                        self.assertTrue({"tap_table", "tap_bench"} <= slots)
                    self.assertFalse(any(f.piece_id in PUBLIC for floor in upper for f in floor.furniture))
                    for f in pieces:
                        self.assertFalse(is_bed_piece(f.piece_id))
                        self.assertFalse(position_clear(ground, f.x + f.w//2, f.y + f.h//2))
                        self.assertIsNotNone(InteriorSystem.fixture_use_position(ground, f))
                        self.assertFalse(any(f.rect.overlaps(g.rect) for g in ground.furniture if g != f))

    def test_preparation_order_reload_and_inventory_binding(self):
        prepared = {kind: self.floors(kind)[0].to_dict() for kind in FITTINGS}
        for kind in reversed(FITTINGS):
            ground = InteriorPlan.from_dict(prepared[kind])
            self.assertEqual(furnish_plan(ground, self.registry), 0)
            self.assertEqual(ground.to_dict(), self.floors(kind)[0].to_dict())
            state = LivingWorldState()
            state.interiors[ground.uid] = ground
            materialize_storage(state, ground, self.registry)
            by_fixture = {c.interior_furniture_uid: c for c in state.containers.values()}
            self.assertEqual(len(by_fixture), len(state.containers))
            for f in ground.furniture:
                if f.piece_id in PUBLIC and (rule := storage_function(f.piece_id)):
                    store = by_fixture[f.uid]
                    self.assertEqual(store.profile_id, rule["profile"])
                    self.assertFalse(store.items)
                    store.items["core:bread"] = 1
            before = state.to_dict()
            restored = LivingWorldState.from_dict(before)
            materialize_storage(restored, restored.interiors[ground.uid], self.registry)
            self.assertEqual(before, restored.to_dict())

    @skipIf(pg is None, "requires graphics")
    def test_registered_cutouts_are_shared_fitted_and_observational(self):
        visuals = VisualRegistry.load_default()
        materials = GpuMaterialSource(pg)
        term = SimpleNamespace(pg=pg)
        plan = self.floors("inn")[0]
        before = plan.to_dict()
        seen = set()
        for uid, row in furnishing_catalog()["pieces"].items():
            path = visuals.resolve(visuals.ref("interiors", uid))
            if not path or path.parent.name != "guild":
                continue
            with self.subTest(uid=uid):
                self.assertEqual(visuals.resolve(visuals.ref("settlement_pieces", uid)), path)
                image = furniture_plate(pg, fixture_kind(uid))
                pixels = pg.image.tobytes(image, "RGBA")
                self.assertNotIn(pixels, seen)
                seen.add(pixels)
                self.assertLessEqual(max(image.get_size()), 96)
                self.assertIn(0, pixels[3::4])
                canvas = pg.Rect(0, 0, row["width"]//20, round(row["depth"]*row["height_ratio"]/20))
                sprite = _furniture_sprite(term, path, canvas, piece_id=uid)
                self.assertLessEqual(sprite.get_width(), canvas.w)
                self.assertLessEqual(sprite.get_height(), canvas.h)
                gl = fixture_source(materials, visuals, uid)
                self.assertEqual(gl[3:], (image.get_width()+4, image.get_height()+4))
        self.assertEqual(len(seen), 20)
        self.assertEqual(plan.to_dict(), before)

    @skipIf(pg is None, "requires graphics")
    def test_pier_has_full_deck_and_bounded_admitted_edge_variants(self):
        visuals = VisualRegistry.load_default()
        piece = self.registry.settlement_pieces["core:dock_walk_piece"]
        def deck(bits):
            return surface(pg, visuals, piece.id, piece.material, piece.tags, bits)
        self.assertIs(deck(1), deck(1 | (1 << 8)))
        self.assertNotEqual(pg.image.tobytes(deck(1), "RGBA"), pg.image.tobytes(deck(15), "RGBA"))
        self.assertEqual(pg.mask.from_surface(deck(1)).count(), 64 * 64)
        self.assertTrue(piece.passable)
