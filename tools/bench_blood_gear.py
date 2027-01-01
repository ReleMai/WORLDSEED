"""Compare equipment modifiers with Python over every supported base/bonus pair."""
from array import array
from itertools import chain
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.blood_terrain.worker import terrain_worker
from worldseed.systems.gear_traits import adjusted_stats


def cases():
    # Offset each column independently so a transposition cannot pass parity.
    for base in range(251):
        bases = tuple((base + 37*i) % 251 for i in range(5))
        for offset in range(136):
            bonuses = tuple((offset + 19*i) % 136 - 60 for i in range(5))
            yield bases + bonuses


def native(client, rows):
    payload = array("i", chain.from_iterable(rows))
    words, ns = client.simulation("ws_gear_v1", array("i", [1]), payload, 6 * len(rows))
    return [tuple(words[i:i + 6]) for i in range(0, len(words), 6)], ns


def compare(client, rows, rounds):
    samples = []
    for i in range(5 + rounds):
        start = perf_counter_ns()
        expected = [adjusted_stats(*row) for row in rows]
        split = perf_counter_ns()
        actual, elapsed = native(client, rows)
        end = perf_counter_ns()
        if expected != actual:
            raise AssertionError("Blood equipment modifiers differ from Python")
        if i >= 5:
            samples.append((split - start, elapsed, end - split))
    return dict(rows=len(rows), rounds=rounds, median_us={
        name: round(median(values) / 1000, 2)
        for name, values in zip(("python", "blood_dll", "blood_with_transport"), zip(*samples))
    })


def benchmark():
    rows = list(cases())
    with terrain_worker(require_full=True) as client:
        for first in range(0, len(rows), 16000):
            batch = rows[first:first + 16000]
            actual, _ = native(client, batch)
            for row, result in zip(batch, actual, strict=True):
                if result != adjusted_stats(*row):
                    raise AssertionError(f"Equipment modifiers disagree for {row}")
        return dict(verified_rows=len(rows), timings=[
            compare(client, rows[::31][:n], 100) for n in (1, 1024)
        ])


if __name__ == "__main__":
    print(json.dumps(benchmark(), indent=2))
