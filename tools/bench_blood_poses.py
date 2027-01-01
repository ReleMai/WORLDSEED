"""Time one complete atlas batch. Run bench_town_frames separately for display times."""
from __future__ import annotations

import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.blood_terrain.poses import native_cells, pose_batches
from tools.blood_terrain.worker import terrain_worker
from worldseed.presentation import clip_phases, player_clips


def benchmark():
    data = player_clips.catalog()
    specs = clip_phases.specifications(data)
    columns = data['columns']
    python, worker, dll, built = [], [], [], []
    with terrain_worker(require_full=True) as client:
        with pose_batches(client, verify=True) as stats:
            if stats['verified'] != 1:
                raise RuntimeError('Missing frame verification')
        for i in range(105):
            start = perf_counter_ns()
            expected = clip_phases.python_cells(specs)
            split = perf_counter_ns()
            actual, elapsed = native_cells(client, specs)
            received = perf_counter_ns()
            table = clip_phases.phase_table(specs, actual, columns)
            done = perf_counter_ns()
            if expected != list(actual) or table != player_clips.phase_index():
                raise AssertionError('Atlas disagreement')
            if i >= 5:
                python.append(split - start)
                worker.append(received - split)
                dll.append(elapsed)
                built.append(done - received)
    return dict(facings=len(specs), phases=stats['cells'], rounds=len(dll),
                median_us={name: round(median(values) / 1000, 2)
                           for name, values in (('python_cells', python), ('blood_dll', dll),
                                                ('blood_with_transport', worker), ('validated_index', built))})


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
