"""Repeatable movement input and bounded observations for bench_market."""
from __future__ import annotations

from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
from hashlib import sha256
import json
from operator import attrgetter
from time import perf_counter, thread_time
from unittest.mock import patch

from worldseed.entities.components import Inventory, Vitals
from worldseed.profiling import RuntimeProfiler
from worldseed.sim.realtime import RealtimeSimulationDriver
from worldseed.systems import ai

FPS = 30  # Script clock only. Wall time never controls the replay.
LEG = 15
MAX_FRAMES = 3600  # One full minute of scripted movement at 60 Hz.
THRESHOLDS = (16.7, 33.3, 50, 100)


def timed_method(sim, profiler, name):
    """Instrument an instance for the duration of a single probe."""
    path, key = name.rsplit('.', 1)
    owner = attrgetter(path)(sim)
    method = getattr(owner, key)

    def call(*args, **kwargs):
        with profiler.measure(name):
            return method(*args, **kwargs)
    return patch.object(owner, key, call)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             allow_nan=False).encode()).hexdigest()


def position(sim):
    p = sim.player_pos
    return [p.x, p.y, p.z, sim.state.player_fx, sim.state.player_fy]


def authority(sim):
    """Compare the actual save projection, pending tile edits and live clock."""
    state = sim.state.to_dict()
    state.pop('last_offline_wall_time')  # Set from time.time() at every open.
    return digest([state, sim.turn, sim.clock.minute, position(sim),
                   sorted(sim.visible_tiles_set), sim.world.revision,
                   asdict(sim.entities.get(sim.player_id, Inventory)),
                   asdict(sim.entities.get(sim.player_id, Vitals)),
                   sorted((p.x, p.y, p.z, v) for p, v in sim.world.dirty_tiles.items())])


def load_counts(sim):
    # Deliberately outside the frame loop.
    state, p = sim.state, sim.player_pos
    tiers, residents = Counter(), Counter()
    local = []
    for npc in state.npcs.values():
        if npc.alive:
            tier = sim.lod.npc_tier(p, npc)
            tiers[tier] += 1
            if tier == 'A':
                local.append(npc.uid)
    for town in state.settlements.values():
        residents[sim.lod.settlement_tier(p, town)] += town.population
    return dict(npcs=len(state.npcs), living_by_tier=dict(tiers), active_npcs=len(local),
                active_ids_sha256=digest(sorted(local)), households=len(state.households),
                settlements=len(state.settlements), residents=sum(residents.values()), residents_by_tier=dict(residents),
                regions=len(state.realized_regions), position=position(sim), minute=sim.clock.minute)


class FrameProfiler(RuntimeProfiler):
    """Use the engine's percentile rules and keep phase detail for the slowest frame."""
    def __init__(self):
        super().__init__(enabled=True, max_samples=MAX_FRAMES, max_stages=64)
        self.current = Counter()
        self.slowest = None
        self.over = {str(limit): 0 for limit in THRESHOLDS}

    def record(self, name, elapsed_ms):
        super().record(name, elapsed_ms)
        if self.enabled and (name in self.current or len(self.current) < self.max_stages):
            self.current[name] += elapsed_ms

    def finish(self, frame, wall, cpu, advanced, crossed):
        self.record('wall', wall)
        self.record('thread_cpu', cpu)
        self.record('minute_wall' if advanced else 'ordinary_wall', wall)
        if crossed:
            self.record('tile_crossing_wall', wall)
        for limit in THRESHOLDS:
            self.over[str(limit)] += int(wall > limit)
        if self.slowest is None or wall > self.slowest['ms']['wall']:
            self.slowest = dict(frame=frame, advanced=advanced, tile_crossing=crossed,
                                ms=dict(self.current))
        self.current.clear()


def trace(sim, warmup, frames, terminal=None, *, observe=True):
    """Run on a fresh disposable world. Control omits both display and instrumentation."""
    if not (0 <= warmup <= MAX_FRAMES and 1 <= frames <= MAX_FRAMES):
        raise ValueError('invalid movement trace length')
    if terminal is not None:
        if not observe:
            raise ValueError('control runs must be simulation-only')
        from tools.market_gpu import gpu_counts, gpu_settings

    sim.set_free_movement_enabled(True)
    driver = RealtimeSimulationDriver(sim)
    driver.resume(now=0)
    profiler = FrameProfiler()
    profiler.enabled = False
    counts = {}
    movement = Counter()
    path_counts = Counter(requests=0, candidate_cost_queries=0)
    original = ai.local_path

    def count_path(start, goal, is_passable, *args, **kwargs):
        path_counts['requests'] += 1

        def cost(p):
            path_counts['candidate_cost_queries'] += 1
            return is_passable(p)
        with profiler.measure('ai.local_path'):
            return original(start, goal, cost, *args, **kwargs)

    report = dict(start=load_counts(sim), initial_sha256=authority(sim))
    db = sim.world.delta_source
    writes = db.connection.total_changes
    trajectory = sha256()
    visible = sha256()
    with ExitStack() as stack:
        for owner in (sim, sim.debug, sim.settlement_physicalization):
            stack.enter_context(patch.object(owner, 'profiler', profiler))
        for i in range(warmup + frames):
            if i == warmup:
                report['measured_start'] = load_counts(sim)
                profiler.enabled = observe
                if observe:
                    stack.enter_context(patch.object(ai, 'local_path', count_path))
                    for name in ('npcs.tick_update', 'world.generator.generate_chunk'):
                        stack.enter_context(timed_method(sim, profiler, name))
            before = position(sim)
            if observe:
                started = perf_counter()
                cpu_start = thread_time()
            with profiler.measure('scripted_input'):
                if terminal is not None:
                    pg = terminal._native_pg
                    if any(event.type == pg.QUIT for event in pg.event.get()):
                        raise SystemExit('Benchmark cancelled')
                    if pg.display.get_window_size() != (terminal.width, terminal.height):
                        raise RuntimeError('Window size changed during benchmark')
                dx = 1 if i // LEG % 2 == 0 else -1
            with profiler.measure('simulation'):
                advanced = driver.pump(now=(i + 1) / FPS)
                sim.update_free_movement(1 / FPS, dx, 0, False)
            if terminal is not None:
                with profiler.measure('presentation'):
                    terminal.present_game(sim.registry, sim.world, sim.entities, sim, sim.player_id)
            if observe:
                cpu = (thread_time() - cpu_start) * 1000
                wall = (perf_counter() - started) * 1000
                if i == 0:
                    report['first_frame_ms'] = wall
                    if terminal is not None:
                        report['display'] = gpu_settings(terminal)
            after = position(sim)
            trajectory.update(repr((after, sim.clock.minute)).encode())
            if i < warmup or not observe:
                continue
            crossed = before[:3] != after[:3]
            profiler.finish(i - warmup, wall, cpu, advanced, crossed)
            movement['tile_crossings'] += int(crossed)
            movement['moving_frames'] += int(before != after)
            movement['advanced_minutes'] += advanced
            if terminal is not None:
                sample = gpu_counts(terminal)
                visible.update(repr(sorted((k, v) for k, v in sample.items()
                                           if k.startswith('visible_'))).encode())
                for key, value in sample.items():
                    row = counts.setdefault(key, dict(min=value, max=value, total=0))
                    row['min'] = min(row['min'], value)
                    row['max'] = max(row['max'], value)
                    row['total'] += value
    report.update(end=load_counts(sim), final_sha256=authority(sim),
                  trajectory_sha256=trajectory.hexdigest(), db_row_changes=db.connection.total_changes - writes)
    if observe:
        timings = profiler.snapshot()
        report.update(frames=frames, movement=dict(movement), phases=timings['stages'],
                      generated_chunks=timings['stages'].get('world.generator.generate_chunk', {}).get('count', 0),
                      dropped_stages=timings['dropped_stages'], over_ms=profiler.over,
                      slowest=profiler.slowest, ai_local_path=dict(path_counts),
                      counters=counts or None, visible_counts_sha256=visible.hexdigest() if counts else None,
                      script_backlog_minutes=int(driver._accumulator / driver.seconds_per_game_minute))
    return report
