"""New town plans, merchant costumes and cold seasonal collision reads."""
from dataclasses import replace
from types import SimpleNamespace
import unittest

from tools.audit_settlement_layouts import inspect_skeleton, synthetic_fixture
from worldseed.config import DATA_DIR, SETTLEMENT_PLAN_VERSION
from worldseed.content.registry import ContentRegistry
from worldseed.core.coords import WorldPos
from worldseed.systems.household_goods import SUPPLIES
from worldseed.systems.resources import ResourceSystem
from worldseed.systems.settlement_planner import SettlementSkeletonPlanner
from worldseed.systems.state import LivingWorldState, SettlementState


class MarketWardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = ContentRegistry.load(DATA_DIR)

    def test_charter_streets_rebuild_after_conquest_and_have_real_stores(self):
        self._check_charter(SETTLEMENT_PLAN_VERSION)

    def test_v18_charter_remains_pinned_after_conquest(self):
        self._check_charter(18)

    def _check_charter(self, version):
        world, region, uid = synthetic_fixture(self.registry, "agrarian", 110, version=version)
        town = SettlementState(uid, "Reedford", 0, 0, 256, 256, 110, "fen", "sun", "league")
        town.charter_faction_id = town.faction_id
        town.founding_population, town.founding_prosperity = 110, 78
        planner = SettlementSkeletonPlanner(world)
        planner.settlements = {uid: town}
        first = planner.plan(region, uid, 110, faction_id="league")
        self.assertEqual([], inspect_skeleton(world, self.registry, first, True))
        self.assertEqual(version, first.plan.version)
        stands = [s for s in first.structures if s.building_form == "street_stall"]
        self.assertGreaterEqual(len(stands), 2)
        self.assertTrue(any(s.enclosed and s.function=="market" for s in first.structures))
        streets = {p for road in first.roads for p in road.polyline}
        for stand in stands:
            self.assertIn(stand.entrance, streets)
            self.assertTrue(streets.isdisjoint(stand.footprint))
            self.assertEqual(stand.workplace_role, "merchant")
            self.assertFalse(stand.room_ids)
            self.assertFalse(any(r.structure_plan_id == stand.uid for r in first.rooms))
            fixtures = [p for p in first.pieces if p.structure_plan_id == stand.uid]
            self.assertEqual(stand.piece_ids, [p.uid for p in fixtures])
            self.assertEqual(["core:market_stall_piece"], [p.piece_id for p in fixtures])
            self.assertIn((fixtures[0].x, fixtures[0].y), stand.footprint)
        self.assertTrue(any(p.purpose == "field" and p.crop_id for p in first.parcels))
        self.assertEqual(1, sum(p.purpose == "animal_pen" for p in first.parcels))
        town.faction_id = "conqueror"
        self.assertEqual(first.fingerprint, planner.plan(region,uid,900,refresh=True,
                         faction_id=town.faction_id).fingerprint)
        old = SettlementSkeletonPlanner(world, 17).plan(region, uid, 110)
        self.assertFalse(any(s.building_form == "street_stall" for s in old.structures))
        self.assertGreater(len(first.structures), len(old.structures))

    def test_small_fenced_fields_when_no_contiguous_estate_fits(self):
        world, region, uid = synthetic_fixture(self.registry, "agrarian", 110, version=18)
        planner = SettlementSkeletonPlanner(world)
        planner._large_farm_layout = lambda *args, **kwargs: None
        skeleton = planner.plan(region, uid, 110)
        self.assertEqual([], inspect_skeleton(world, self.registry, skeleton, True))
        fields = [p for p in skeleton.parcels if p.purpose == "field"]
        self.assertTrue(fields)
        self.assertTrue(all(p.crop_id and p.fertility >= 22 and p.access_road_id for p in fields))
        self.assertTrue(any(p.purpose == "farm_service" for p in skeleton.parcels))
        self.assertEqual(1, sum(p.purpose == "animal_pen" for p in skeleton.parcels))
        self.assertEqual(len(fields), sum(s.function == "farm_field" for s in skeleton.structures))

    def test_cold_collision_matches_full_generation_each_season(self):
        from worldseed.core.clock import DAYS_PER_SEASON
        terrain = self.registry.terrains["core:forest"]
        fields = SimpleNamespace(temperature=45000, moisture=48000, fertility=48000)
        samples = []
        def sample(p):
            samples.append(p)
            return fields
        world = SimpleNamespace(generator=SimpleNamespace(sample_fields=sample), delta_source=None,
                                tile_at=lambda p: SimpleNamespace(terrain_id=terrain.id, terrain=terrain))
        state = LivingWorldState()
        fast = ResourceSystem(state, self.registry, b"season", world, version=5)
        full = ResourceSystem(state, self.registry, b"season", world, version=5)
        found = 0
        for season in range(4):
            state.clock_minute = season * DAYS_PER_SEASON * 1440
            points = [WorldPos(x,y) for x in range(-16,16) for y in range(-6,6)]
            samples.clear()
            costs = [fast.blocks_movement(p) for p in points]
            self.assertLess(len(samples), len(points))
            for p, blocked in zip(points,costs):
                view = full.feature_at(p)
                self.assertEqual(blocked, bool(view and self.registry.resources[view.feature_id].blocks_movement))
                found += blocked
        self.assertGreater(found, 0)

    def test_merchant_sheet_is_used_by_live_rig_and_ground_objects(self):
        import pygame as pg
        from worldseed.presentation import exchange_art, civic_art
        from worldseed.presentation.actor_poses import Pose
        from worldseed.presentation.character_models import model_surface
        from worldseed.presentation.merchant_art import merchant
        from unittest.mock import patch
        self.assertTrue(all("core:"+i in self.registry.items for group in SUPPLIES.values() for i in group))
        styles = {pg.image.tobytes(civic_art.civic_surface(pg, "core:market_stall_piece", i), "RGBA")
                  for i in range(4)}
        self.assertEqual(len(styles), 4)
        for wet in (True,False):
            self.assertEqual(exchange_art.furrow(pg,wet).get_size(), (32,32))
        base = merchant("merchant:ward", 2)[1]
        with patch.object(exchange_art, "jacket", wraps=exchange_art.jacket) as draw:
            for phase, item in ((0, "core:counting_vest"), (4, "core:alder_robe")):
                actor = replace(base, gear=(("body", item),), pose=Pose(0,1,"walk",phase))
                self.assertGreater(model_surface(pg, actor).get_bounding_rect().height, 40)
            self.assertEqual(draw.call_count, 2)
