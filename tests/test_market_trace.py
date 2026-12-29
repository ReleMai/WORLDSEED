"""Small deterministic replays. Hardware throughput is deliberately not a CI gate."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.test_homestead_safety import prepared_engine
from tools.bench_market import compare_pair, main
from tools.market_trace import FrameProfiler, MAX_FRAMES, authority, load_counts, trace
from worldseed.core.rng import PCG32


class MarketTraceTests(unittest.TestCase):
    def test_thresholds_interpolation_and_slowest_frame(self):
        profiler = FrameProfiler()
        for i, wall in enumerate((16.7, 33.3, 50, 100, 110)):
            profiler.record('simulation', i)
            profiler.finish(i, wall, 1, int(i == 4), i == 1)
        stats = profiler.snapshot()['stages']
        self.assertEqual(profiler.over, {'16.7': 4, '33.3': 3, '50': 2, '100': 1})
        self.assertEqual(stats['wall']['p50_ms'], 50)
        self.assertAlmostEqual(stats['wall']['p95_ms'], 108)
        self.assertAlmostEqual(stats['wall']['p99_ms'], 109.6)
        self.assertEqual(stats['ordinary_wall']['count'], 4)
        self.assertEqual(stats['minute_wall']['count'], 1)
        self.assertEqual(stats['tile_crossing_wall']['count'], 1)
        self.assertEqual(profiler.slowest['ms']['simulation'], 4)

    def test_bounds_apply_before_touching_simulation(self):
        for warmup, frames in ((-1, 1), (MAX_FRAMES + 1, 1), (0, 0), (0, MAX_FRAMES + 1)):
            with self.assertRaises(ValueError):
                trace(None, warmup, frames)
        profiler = FrameProfiler()
        for i in range(MAX_FRAMES + 20):
            profiler.record('simulation', i)
        self.assertEqual(profiler.snapshot()['stages']['simulation']['window_count'], MAX_FRAMES)

    def test_observers_never_prepare_terrain_advance_ai_roll_or_save(self):
        sim, db = prepared_engine(self)
        state = sim.state.to_dict()
        before = db.connection.total_changes
        forbidden = AssertionError('unexpected engine work')
        with (patch.object(sim, '_discover', side_effect=forbidden),
              patch.object(sim.world.generator, 'generate_chunk', side_effect=forbidden),
              patch.object(sim.npcs, 'tick_update', side_effect=forbidden),
              patch.object(PCG32, 'u32', side_effect=forbidden),
              patch.object(db, 'save_state', side_effect=forbidden)):
            self.assertEqual(load_counts(sim), load_counts(sim))
            self.assertEqual(authority(sim), authority(sim))
        self.assertEqual(db.connection.total_changes, before)
        self.assertEqual(sim.state.to_dict(), state)
        sim.state.last_offline_wall_time += 100
        previous = authority(sim)
        sim.state.last_offline_wall_time += 1
        self.assertEqual(previous, authority(sim))
        sim.state.discovered_settlements.append('test')
        self.assertNotEqual(previous, authority(sim))

    def test_same_real_movement_and_minute_with_or_without_observation(self):
        results = []
        for enabled in (False, True):
            sim, db = prepared_engine(self)
            sim._nearby_region_key = (0, 0)
            sim._nearby_ecology_key = (0, 0, 0)
            original = sim.profiler
            with patch.object(sim.world.generator, 'generate_chunk', side_effect=AssertionError):
                result = trace(sim, 5, 55, observe=enabled)
            self.assertIs(sim.profiler, original)
            self.assertNotIn('tick_update', vars(sim.npcs))
            self.assertIsNone(db.load_sim_state())
            results.append(result)
        control, measured = results
        for key in ('start', 'measured_start', 'end', 'initial_sha256', 'final_sha256',
                    'trajectory_sha256', 'db_row_changes'):
            self.assertEqual(control[key], measured[key], key)
        self.assertEqual(measured['movement']['advanced_minutes'], 1)
        self.assertGreater(measured['movement']['tile_crossings'], 0)
        self.assertEqual(measured['phases']['wall']['count'], 55)
        self.assertEqual(measured['generated_chunks'], 0)
        self.assertNotIn('phases', control)
        self.assertIsNone(measured['counters'])
        json.dumps(measured, allow_nan=False)

    def test_different_local_load_prevents_comparison(self):
        active = dict(active_ids_sha256='same')
        a = dict(parity=True, start=active, end=active, measured_start=active,
                 visible_counts_sha256='same', trajectory_sha256='same',
                 phases={'ordinary_wall': {'p95_ms': 10}})
        b = dict(a, phases={'ordinary_wall': {'p95_ms': 11}})
        self.assertAlmostEqual(compare_pair(a, b)['ordinary_p95_change_pct'], 10)
        for key in ('visible_counts_sha256', 'trajectory_sha256', 'display'):
            self.assertIsNone(compare_pair(a, dict(b, **{key: 'different'}))['ordinary_p95_change_pct'])

    def test_no_existing_report_overwrite(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'keep.json'
            path.write_bytes(b'keep')
            with patch('sys.argv', ['bench_market', '--output', str(path)]), patch('sys.stderr'):
                with self.assertRaises(SystemExit):
                    main()
            self.assertEqual(path.read_bytes(), b'keep')
