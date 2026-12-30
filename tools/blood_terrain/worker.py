"""One grid per request, with no DLL or live game objects in the other process's data."""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as ct
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from struct import Struct
from time import perf_counter_ns

from tools.blood_terrain.tables import build_tables
from tools.blood_worker import receive, worker_pipe
from worldseed.world.climate_v8 import ClimateFields
from worldseed.world.generator import WorldFields
from worldseed.world.landforms import LandformFields


LIBRARY = Path(__file__).resolve().parents[2] / "build" / "blood-terrain" / "ws_terrain.dll"
EXPORT = b"ws_sample_v1"
GRID = Struct("=qqIIq")
DURATION = Struct("=Q")
MAX_WORDS = 65536
STRIDE = 21
PROVINCES = ("oceanic_plain", "mountain_chain", "rift_valley", "plateau", "basin", "upland", "lowland")


def validate_grid(x, y, width, height, step):
    if not 1 <= width <= 256 or not 1 <= height <= 256 or step not in (1, 16):
        raise ValueError("expected a 1..256 by 1..256 grid with step 1 or 16")
    if abs(x) > 10**9 or abs(y) > 10**9:
        raise ValueError("origin outside the tested terrain range")


@dataclass(frozen=True, slots=True)
class SampleGrid:
    x: int
    y: int
    width: int
    height: int
    step: int
    values: memoryview
    dll_ns: int

    def contains(self, x, y):
        dx, dy = x - self.x, y - self.y
        return (0 <= dx < self.width * self.step and 0 <= dy < self.height * self.step
                and dx % self.step == 0 and dy % self.step == 0)

    def _index(self, x, y):
        if not self.contains(x, y):
            raise IndexError((x, y))
        return ((y - self.y) // self.step * self.width + (x - self.x) // self.step) * STRIDE

    def land(self, x, y):
        i = self._index(x, y)
        return LandformFields(*self.values[i:i + 8], PROVINCES[self.values[i + 8]])

    def climate(self, x, y):
        i = self._index(x, y)
        return ClimateFields(*self.values[i + 9:i + 20])

    def fields(self, x, y):
        i = self._index(x, y)
        v = self.values
        return WorldFields(v[i + 7], v[i + 10], v[i + 9], v[i + 20])


def _serve(pipe):
    lib = ct.CDLL(str(LIBRARY))
    sample = getattr(lib, EXPORT.decode("ascii"))
    # Generated ws_terrain.h uses a pointer and element count per slice.
    sample.argtypes = [
        ct.c_int64, ct.c_int64, ct.c_uint64, ct.c_uint64, ct.c_int64,
        ct.POINTER(ct.c_int64), ct.c_size_t, ct.POINTER(ct.c_int32), ct.c_size_t,
        ct.POINTER(ct.c_int32), ct.c_size_t,
    ]
    sample.restype = ct.c_int32
    trap = lib.blood_last_trap_code
    trap.argtypes = []
    trap.restype = ct.c_int32
    nodes = (ct.c_int32 * (45 * 45 * 11))()
    with pipe:
        pipe.send_bytes(EXPORT)
        while True:
            try:
                request = pipe.recv_bytes(GRID.size + MAX_WORDS * 8)
            except EOFError:
                return
            grid = GRID.unpack_from(request)
            validate_grid(*grid)
            words, remainder = divmod(len(request) - GRID.size, 8)
            if words < 14 * 8 or remainder:
                raise ValueError("invalid terrain table length")
            data = (ct.c_int64 * words).from_buffer_copy(request, GRID.size)
            output = (ct.c_int32 * (grid[2] * grid[3] * STRIDE))()
            start = perf_counter_ns()
            status = sample(*grid, data, words, nodes, len(nodes), output, len(output))
            error = trap()
            elapsed = perf_counter_ns() - start
            if error or status:
                raise RuntimeError(f"Blood sample failed (trap={error}, status={status})")
            pipe.send_bytes(DURATION.pack(elapsed) + bytes(output))


def _sample(pipe, generator, x, y, width, height, step):
    grid = x, y, width, height, step
    validate_grid(*grid)
    if generator.version not in (8, 9):
        raise ValueError("only WORLDGEN 8 and 9 share this sampling contract")
    data = build_tables(generator, *grid)
    if len(data) > MAX_WORDS:
        raise ValueError("terrain table capacity exceeded")
    pipe.send_bytes(GRID.pack(*grid) + data.tobytes())
    reply = receive(pipe, DURATION.size + width * height * STRIDE * 4)
    elapsed, = DURATION.unpack_from(reply)
    values = memoryview(reply)[DURATION.size:].cast("i")
    provinces = values[8::STRIDE]
    if min(provinces) < 0 or max(provinces) >= len(PROVINCES):
        raise ValueError("invalid landform province")
    return SampleGrid(*grid, values, elapsed)


@contextmanager
def terrain_worker():
    if not LIBRARY.is_file():
        raise FileNotFoundError(f"Build {LIBRARY} first (see docs/handoffs/BLOOD_TERRAIN.md)")
    with worker_pipe(_serve, EXPORT) as host:
        yield partial(_sample, host)
