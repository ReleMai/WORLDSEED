"""Benchmark setup remains deterministic and confined to disposable worlds."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import npc_at, prepared_engine
from tools import market_fixture
from worldseed.core.coords import WorldPos
from worldseed.systems.interior_state import InteriorActor
from worldseed.systems.lod import TIER_D
from worldseed.systems.physicalization import PhysicalizedSettlementCell
from worldseed.systems.state import SettlementState


class MarketFixtureTests(unittest.TestCase):
    def test_new_capital_cannot_overwrite_existing_file(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "occupied.db"
            path.write_bytes(b"untouched")
            with self.assertRaises(FileExistsError):
                market_fixture.make_market(path)
            self.assertEqual(path.read_bytes(), b"untouched")

    def test_choose_clear_pair_with_exterior_sight_at_both_ends(self):
        sim, db = prepared_engine(self)
        physical = sim.settlement_physicalization
        market = WorldPos(10, 10, 0)
        physical.market_points["town"] = market
        # One pair on the frontage and another farther east.
        for x in (10, 11, 15, 16):
            physical._cells[x, 10] = PhysicalizedSettlementCell(x, 10, "town", road_ids=("street",))

        sim.state.npcs["east"] = npc_at("east", (17, 11, 0))
        sim.state.npcs["west"] = npc_at("west", (8, 10, 0))
        sim.npcs.rebuild_spatial_index()
        with (patch.object(physical, "destination_for_function", return_value=market),
              patch.object(sim, "visibility_radius", return_value=3)):
            # Tied crowds prefer proximity. An indoor actor must then drop out.
            self.assertEqual(market_fixture._street_start(sim), market)
            sim.state.interior_actors["west"] = InteriorActor("house", 500, 500)
            changes = db.connection.total_changes
            before = sim.state.to_dict()
            self.assertEqual(market_fixture._street_start(sim), WorldPos(15, 10, 0))
            self.assertEqual(market_fixture._street_start(sim), WorldPos(15, 10, 0))
            self.assertEqual(sim.state.to_dict(), before)
            self.assertEqual(db.connection.total_changes, changes)

    def test_distant_preparation_only_adds_remote_aggregate_towns(self):
        sim, _ = prepared_engine(self)
        town = SettlementState("town", "Gate", 0, 0, 9, 9, 30, "culture", "faith", "faction")
        sim.state.settlements[town.uid] = town
        sim.settlement_physicalization._active_settlement_ids = (town.uid,)
        before = sim.state.to_dict()
        market_fixture._add_distant_markets(sim)
        added = [s for s in sim.state.settlements.values() if s.uid != town.uid]
        self.assertGreater(len(added), 0)
        self.assertLessEqual(len(added), 16 * 4)
        for s in added:
            self.assertEqual(sim.lod.settlement_tier(sim.player_pos, s), TIER_D)
            self.assertIn(f"{s.region_x},{s.region_y}", sim.state.realized_regions)
        after = sim.state.to_dict()
        for name in ("npcs", "households", "discovered_tiles", "discovered_chunks", "discovered_settlements"):
            self.assertEqual(before[name], after[name])
        self.assertEqual(before["settlements"]["town"], after["settlements"]["town"])
