"""Disposable live boundary benchmark checks with no speed thresholds."""
import json
import unittest
from unittest.mock import patch

from tests import test_interior_engine
from tools.market_boundaries import measure_boundaries
from worldseed import app
from worldseed.config import AUTOSAVE_TURNS
from worldseed.sim.commands import WaitCommand
from worldseed.systems.state import MigrationCohortState, SettlementState


class MarketBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.sim, _ = test_interior_engine.InteriorEngineTests.prepared_simulation(self)
        self.db = self.sim.world.delta_source

    def test_real_checkpoint_and_limited_hour_and_day(self):
        sim = self.sim
        profiler = sim.profiler
        start = sim.clock.minute
        with patch.object(self.db, "backup", side_effect=AssertionError("autosave backup")):
            report = measure_boundaries(sim)
        json.dumps(report, allow_nan=False)
        self.assertEqual(set(report["skipped"]), {"arrival"})
        save, hour, day = report["samples"]
        self.assertEqual(save["minute"], start + AUTOSAVE_TURNS)
        self.assertEqual(self.db.load_sim_state()["clock_minute"], save["minute"])
        self.assertGreater(save["state_bytes"], 0)
        self.assertIn("save.commit", save["phase_ms"])
        self.assertTrue(hour["hour"])
        self.assertIn("npcs.decision_update", hour["phase_ms"])
        self.assertTrue(day["day"])
        self.assertIn("economy.daily_update", day["phase_ms"])
        self.assertIn("economy._ensure_routes", day["phase_ms"])
        self.assertIn("economy._create_caravans", day["phase_ms"])
        self.assertIn("simulation.wait_minute", day["phase_ms"])
        self.assertIs(sim.profiler, profiler)
        self.assertNotIn("decision_update", vars(sim.npcs))
        self.assertNotIn("_logging_plan", vars(sim.professions))
        self.assertNotIn("materialize_region", vars(sim.territory))

    def test_arrival_only_reported_on_processing_tick(self):
        sim = self.sim
        sim.state.settlements["dest"] = SettlementState("dest", "Destination", 0, 0, 0, 0, 5, "", "", "")
        deadline = sim.clock.minute + 75
        trip = MigrationCohortState("trip", "origin", "dest", 1, "work", sim.clock.minute, deadline)
        sim.state.migration_cohorts[trip.uid] = trip
        report = measure_boundaries(sim)
        self.assertFalse(report["skipped"])
        arrival, = [s for s in report["samples"] if s["arrived"]]
        self.assertEqual(arrival["earliest_due_minute"], deadline)
        self.assertEqual(arrival["minute"], (deadline + 59) // 60 * 60)
        self.assertEqual(trip.status, "arrived")

    def test_combat_pause_skips_samples_and_checkpoint(self):
        with patch.object(self.sim, "combat_active", return_value=True):
            report = measure_boundaries(self.sim)
        self.assertEqual(set(report["skipped"]), {"autosave", "arrival", "hour", "day"})
        self.assertEqual(report["samples"], [])
        self.assertIsNone(self.db.load_sim_state())

    def test_state_matches_uninstrumented_live_replay(self):
        sim = self.sim
        other, _ = test_interior_engine.InteriorEngineTests.prepared_simulation(self)
        report = measure_boundaries(sim)
        save, hour, day = report["samples"]
        for _ in range(AUTOSAVE_TURNS):
            self.assertEqual(other.advance_realtime(1), 1)
        db = other.world.delta_source
        ctx = app.GameContext(db, other.registry, other.world, other.entities, other, other.player_id)
        app._save(ctx, backup=False)
        for _ in range(60 - AUTOSAVE_TURNS):
            self.assertEqual(other.advance_realtime(1), 1)

        def progress(command, minutes, advance):
            advance(minutes - 1)
            advance(1)

        with patch.object(other, "_action_progress_callback", progress, create=True):
            other.execute(WaitCommand(other.player_id, day["minute"] - other.clock.minute))

        self.assertEqual(sim.clock.minute, other.clock.minute)
        self.assertEqual(sim.turn, other.turn)
        # Routine saves record wall time for offline catch-up.
        for observed, reference in ((self.db.load_sim_state(), db.load_sim_state()),
                                    (sim.state.to_dict(), other.state.to_dict())):
            observed.pop("last_offline_wall_time")
            reference.pop("last_offline_wall_time")
            self.assertEqual(observed, reference)
