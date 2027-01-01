"""Dune Court elevations belong to the public shell and its actual thresholds."""
from dataclasses import replace
from hashlib import sha256
import json
from types import SimpleNamespace
from unittest import TestCase, skipUnless

from worldseed.config import DATA_DIR, PACKAGE_ROOT
from worldseed.presentation import regional_art
from worldseed.presentation.gpu_buildings import (PreparedBuildingDoor, PreparedBuildingShell,
    building_commands, building_hit_regions)
from worldseed.presentation.gpu_scene_bridge import GpuMaterialSource
from worldseed.presentation.modular_facade import paint
from worldseed.presentation.portal_art import CANVAS
from worldseed.presentation.worldspace import WorldCamera, WorldFoot
from worldseed.systems.building_shells import BuildingShell
from worldseed.systems.exterior_memory import RememberedShell, shell_thresholds
from worldseed.systems.settlement_regions import facade_variant
from worldseed.systems.state import pos_key
from worldseed.ui.exterior_view import _composed_surface, draw_shells, shell_at_pointer

try:
    import pygame as pg
except ImportError:
    pg = None


ATLAS = PACKAGE_ROOT / "assets/atlases/dune_court.png"
SIZE = (288, 240)  # Six by five cells at the shared native fit of 48 px per cell.


def shell(job="residence", uid="home"):
    cells = tuple((x, y) for y in range(5) for x in range(6))
    return BuildingShell(uid, "town", job, "core:house", cells, (2, 4), "street", 0,
                         "rectangular", (0, 0, 5, 4), regional_style="dune_court")


def lots_for(job):
    return {regional_art.dune_slot(job, f"lot:{n}"): f"lot:{n}" for n in range(128)}


def image_digest(image):
    return sha256(pg.image.tobytes(image, "RGBA")).digest()


class DuneCourtTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = json.loads(ATLAS.with_suffix(".json").read_text(encoding="utf-8"))
        cls.variants = cls.index["variants"]

    def test_all_enclosed_jobs_and_home_aliases_are_reachable(self):
        profiles = json.loads((DATA_DIR / "interior_templates.json").read_text(encoding="utf-8"))
        jobs = {job for profile in profiles["profiles"] for job in profile["functions"]}
        # The harbor planner also encloses a shipyard, using the generic interior.
        jobs.add("shipyard")
        self.assertEqual(set(self.variants), jobs - set(CANVAS) - {"*", "outskirt_camp"})
        for job, slots in self.variants.items():
            with self.subTest(job=job):
                self.assertGreaterEqual(len(set(slots)), 6 if job == "residence" else 2)
                self.assertEqual(set(lots_for(job)), set(slots))
        for alias in ("house", "cottage", "outskirt_camp"):
            self.assertEqual(regional_art.dune_slot(alias, "home"),
                             regional_art.dune_slot("residence", "home"))
        for job in (*CANVAS, "log_cabin", "unknown"):
            self.assertIsNone(regional_art.dune_slot(job, "home"))

    @skipUnless(pg, "requires pygame")
    def test_distinct_atlas_cells_reach_both_renderers_before_and_after_entry(self):
        sheet = pg.image.load(str(ATLAS))
        self.assertEqual((self.index["columns"], self.index["cell"]), (8, 128))
        self.assertTrue(sheet.get_masks()[3])
        self.assertEqual(sheet.get_width(), 8 * 128)
        self.assertEqual(sheet.get_height() % 128, 0)
        term = SimpleNamespace(pg=pg)
        materials = GpuMaterialSource(pg)
        camera = WorldCamera(WorldFoot(3, 2.5), *SIZE, 48)
        viewport = pg.Rect((0, 0), SIZE)
        sources = set()
        for job, slots in self.variants.items():
            lots = lots_for(job)
            rendered = set()
            for slot in slots:
                with self.subTest(job=job, slot=slot):
                    cell = sheet.subsurface((slot % 8 * 128, slot // 8 * 128, 128, 128))
                    source = cell.subsurface(cell.get_bounding_rect(32))
                    self.assertGreater(pg.mask.from_surface(source, 32).count(), 1024)
                    digest = image_digest(source)
                    self.assertEqual(image_digest(regional_art.dune_plate(pg, slot)), digest)
                    self.assertNotIn(digest, sources)
                    sources.add(digest)
                    building = shell(job, lots[slot])
                    before = facade_variant(building, None)
                    self.assertEqual(before, "dune_court|")
                    visible = frozenset((*p, 0) for p in building.footprint)
                    door = PreparedBuildingDoor(building.door_uid, (*building.entrance, 0))
                    row = PreparedBuildingShell(building, visible, before, door)
                    body, leaf = building_commands((row,), camera, materials)
                    self.assertEqual((body.image_w, body.image_h), SIZE)
                    self.assertAlmostEqual((leaf.bounds[0] + leaf.bounds[2]) / 2, 2.5 * 48)
                    self.assertAlmostEqual(leaf.bounds[3], 4.94 * 48)
                    # The intact roof must be this lot's source, above the sign and door.
                    roof = pg.Surface((SIZE[0], SIZE[1] // 2), pg.SRCALPHA)
                    roof.blit(pg.transform.scale(source, SIZE), (0, 0))
                    self.assertEqual(sha256(body.rgba[:len(body.rgba)//2]).digest(), image_digest(roof))
                    digest = sha256(body.rgba).digest()
                    self.assertNotIn(digest, rendered)
                    rendered.add(digest)
                    for plan in (None, SimpleNamespace(variant_id="core:slate_townhouse")):
                        plans = {"interior:" + building.uid: plan} if plan else {}
                        cpu = _composed_surface(term, building, viewport, plans)
                        self.assertEqual(image_digest(cpu), digest)
                        pinned = replace(row, variant_id=facade_variant(building, plan))
                        after = building_commands((pinned,), camera, materials)[0]
                        self.assertEqual(sha256(after.rgba).digest(), digest)

    @skipUnless(pg, "requires pygame")
    def test_narrow_chamfered_cottages_retain_their_elevations(self):
        # A clipped four-cell lot has only a two-cell central wing.
        cells = tuple((x, y) for x in range(4) for y in range(5)
                      if x in (1, 2) or y not in (0, 4))
        for slot, uid in lots_for("residence").items():
            building = replace(shell(uid=uid), footprint=cells, bounds=(0, 0, 3, 4),
                               building_form="chamfered_cottage")
            facade = paint(pg, building, 192, 240, facade_variant(building, None))
            for x in (0, 3):
                for y in (0, 4):
                    corner = facade.subsurface((x * 48, y * 48, 48, 48))
                    self.assertEqual(pg.mask.from_surface(corner).count(), 0)
            center = facade.subsurface((48, 0, 96, 120))
            roof = pg.Surface(center.get_size(), pg.SRCALPHA)
            roof.blit(pg.transform.scale(regional_art.dune_plate(pg, slot), (96, 240)), (0, 0))
            self.assertEqual(image_digest(center), image_digest(roof))

    @skipUnless(pg, "requires pygame")
    def test_courtyard_and_observed_doors_match_on_both_renderers(self):
        base = shell("smithy", "forge")
        points = (base.entrance, (3, 0), (0, 2), (5, 2))
        building = replace(base, footprint=tuple(p for p in base.footprint if p != (3, 2)),
                           building_form="courtyard", entrances=points,
                           door_uids=("street", "back", "west", "east"))
        saved = RememberedShell(building, facade_variant(building, None))
        self.assertEqual(RememberedShell.from_row(saved.to_row()), saved)
        camera = WorldCamera(WorldFoot(3, 2.5), *SIZE, 48)
        term = SimpleNamespace(pg=pg, screen=pg.Surface(SIZE))
        viewport = term.screen.get_rect()
        materials = GpuMaterialSource(pg)
        for hidden in (None, (5, 2)):
            cells = {(*p, 0) for p in building.footprint if p != hidden}
            doors = [PreparedBuildingDoor(uid, (*p, 0)) for p, uid in shell_thresholds(building)
                     if p != hidden]
            row = PreparedBuildingShell.observed(building, cells, saved.variant_id, doors)
            commands = building_commands((row,), camera, materials)
            gpu = building_hit_regions((row,), commands, pg, viewport)
            cpu = []
            known = {pos_key(*p) for p in cells}
            draw_shells(term, (building,), viewport, 0, 0, 48, known, known, cpu, composed=True)
            for hits in (cpu, gpu):
                context = {"used": viewport, "shell_hit_regions": hits}
                self.assertIsNone(shell_at_pointer(context, (168, 120)))
                portals = {hit["target"]: hit["rect"] for hit in hits if hit["kind"] == "door"}
                self.assertEqual(set(portals), set(points) - {hidden})
                for (x, y), rect in portals.items():
                    cell = pg.Rect(x * 48, y * 48, 48, 48)
                    if (x, y) == building.entrance:
                        self.assertAlmostEqual(rect.centerx, cell.centerx, delta=1)
                        self.assertAlmostEqual(rect.bottom, cell.bottom - 3, delta=1)
                        # GPU hit regions round both edges outwards.
                        self.assertAlmostEqual(rect.top, cell.y + (.94 - 1.55) * 48, delta=1)
                        role = "door"
                    else:
                        self.assertTrue(cell.contains(rect))
                        role = f"door@{x},{y}"
                    self.assertEqual(shell_at_pointer(context, rect.center), (building, role))

    @skipUnless(pg, "requires pygame")
    def test_other_regions_keep_their_roofs_and_cabins_and_tents_bypass_the_atlas(self):
        roofs = {image_digest(paint(pg, shell(), *SIZE, style + "|"))
                 for style in ("dune_court", "pine_march", "reed_coast")}
        self.assertEqual(len(roofs), 3)
        for job in (*CANVAS, "log_cabin"):
            self.assertIsNone(regional_art.wing(pg, "dune_court", job, SIZE, 6, {2}, None))
        cabin = replace(shell(), building_form="log_cabin_01")
        self.assertEqual(image_digest(paint(pg, cabin, *SIZE, "dune_court|")),
                         image_digest(paint(pg, cabin, *SIZE)))
