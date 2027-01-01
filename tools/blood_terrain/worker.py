"""One grid per request, with no DLL or live game objects in the other process's data."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
import ctypes as ct
from dataclasses import dataclass
from pathlib import Path
from struct import Struct
from time import perf_counter_ns

from tools.blood_worker import receive, worker_pipe


LIBRARY = Path(__file__).resolve().parents[2] / "build" / "blood-terrain" / "ws_terrain.dll"
EXPORT = b"ws_sample_v1"
GRID = Struct("=qqIIqI")
MAX_WATER = 128 + 64 * 7 * 5  # 8x8 drainage pairs plus up to seven segments per node
POTENTIAL_WORDS = 64 * 64 * 12
SITE_WORDS = 64 * 64 * 14
SITE_WATER = 128 + 64 * 7 * 7
LAKE_WORDS = 18
MAX_ACTORS = 4096
PREVIEW_KERNELS = (
    "ws_decisions_v1", "ws_outdoor_v1", "ws_extraction_v1", "ws_schedule_v1", "ws_window_v1",
    "ws_indoor_move_v1", "ws_spatial_v1", "ws_labor_v1", "ws_nature_v1", "ws_society_v1",
    "ws_execution_v1", "ws_markets_v1", "ws_industry_v1", "ws_husbandry_v1", "ws_kinship_v1",
    "ws_poses_v1",
)
# The optional batch benchmark does not change the preview's DLL requirements.
SIMULATION = PREVIEW_KERNELS + ("ws_gear_v1",)
MAX_QUADS = 8192
SIM_FRAME = Struct("=cBIII")
MAX_SIM_WORDS = 240000
RESIDENT_WINDOW = 128
RESIDENT_WORDS = 23
ROAD = Struct("=4i")
MAX_ROAD_CELLS = 512 * 512
FRONTAGE_STRIDE = 514
DURATION = Struct("=Q")
MAX_WORDS = 65536
MAX_POINTS = 2048
PAIR = Struct("=cI")
STRIDE = 21
PROVINCES = ("oceanic_plain", "mountain_chain", "rift_valley", "plateau", "basin", "upland", "lowland")


def build_tables(*args):
    # The spawned DLL worker never needs the Python world generator.
    from tools.blood_terrain.tables import build_tables as pack
    return pack(*args)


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
        from worldseed.world.landforms import LandformFields
        i = self._index(x, y)
        return LandformFields(*self.values[i:i + 8], PROVINCES[self.values[i + 8]])

    def climate(self, x, y):
        from worldseed.world.climate_v8 import ClimateFields
        i = self._index(x, y)
        return ClimateFields(*self.values[i + 9:i + 20])

    def fields(self, x, y):
        from worldseed.world.generator import WorldFields
        i = self._index(x, y)
        v = self.values
        return WorldFields(v[i + 7], v[i + 10], v[i + 9], v[i + 20])


@dataclass(frozen=True, slots=True)
class SparseGrid(SampleGrid):
    offsets: dict[tuple[int, int], int]

    def contains(self, x, y):
        return (x, y) in self.offsets

    def _index(self, x, y):
        try:
            return self.offsets[x, y]
        except KeyError:
            raise IndexError((x, y)) from None


def _batch_request(request, nodes, sparse, resources, surface, spawn, roads, worksite, frontages, kernels):
    """Validate the frame before creating disjoint native input and output buffers."""
    kind, count = PAIR.unpack_from(request)
    if kind in kernels:
        fn, header, stride, extra, limit = kernels[kind]
        start = PAIR.size + header * 4
        if not 1 <= count <= limit or len(request) != start + count * stride * 4:
            raise ValueError("invalid simulation batch")
        params = (ct.c_int32 * header).from_buffer_copy(request, PAIR.size)
        rows = (ct.c_int32 * (count * stride)).from_buffer_copy(request, start)
        words = 361 if kind == b"I" else count + extra
        return fn, (params, rows), (ct.c_int32 * words)()
    if kind == b"W":
        start = PAIR.size + 8 * count
        size, extra = divmod(len(request) - start, 8)
        if not 1 <= count <= 4096 or extra or not 0 <= size <= 16384:
            raise ValueError("invalid worksite request")
        cells = (ct.c_int32 * (2 * count)).from_buffer_copy(request, PAIR.size)
        streets = (ct.c_int32 * (2 * size)).from_buffer_copy(request, start)
        return worksite, (cells, streets), (ct.c_int32 * (3 + count * 12))()
    if kind == b"F":
        start = PAIR.size + 8
        size = len(request) - start - 4 * count
        if not 1 <= count <= 128 or not 1 <= size <= 128 * 128:
            raise ValueError("invalid facade request")
        shape = (ct.c_int32 * 2).from_buffer_copy(request, PAIR.size)
        grid = (ct.c_uint8 * size).from_buffer_copy(request, start)
        starts = (ct.c_int32 * count).from_buffer_copy(request, start + size)
        return frontages, (shape, grid, starts), (ct.c_int32 * (count * FRONTAGE_STRIDE))()
    if kind == b"S":
        start = PAIR.size + 8 * count
        size, extra = divmod(len(request) - start, 8)
        if not 112 <= count <= MAX_WORDS or extra or not 1 <= size <= MAX_POINTS:
            raise ValueError("invalid sparse terrain request")
        data = (ct.c_int64 * count).from_buffer_copy(request, PAIR.size)
        points = (ct.c_int32 * (2 * size)).from_buffer_copy(request, start)
        return sparse, (data, points, nodes), (ct.c_int32 * (size * STRIDE))()
    if kind == b"R":
        start = PAIR.size + 4 * 8192
        if not 4 <= count <= MAX_WORDS or len(request) != start + 4 * count:
            raise ValueError("invalid resource request")
        cells = (ct.c_int32 * 8192).from_buffer_copy(request, PAIR.size)
        definitions = (ct.c_int32 * count).from_buffer_copy(request, start)
        return resources, (cells, definitions), (ct.c_int64 * 2048)()
    if kind in (b"T", b"U"):
        start = PAIR.size + 8 * count
        end = start + 4 * 1024 * STRIDE
        size, extra = divmod(len(request) - end, 4)
        if not 85 <= count <= 4096 or extra or not 1 <= size <= (SITE_WATER if kind == b"U" else MAX_WATER):
            raise ValueError("invalid surface request")
        data = (ct.c_int64 * count).from_buffer_copy(request, PAIR.size)
        terrain = (ct.c_int32 * (1024 * STRIDE)).from_buffer_copy(request, start)
        water = (ct.c_int32 * size).from_buffer_copy(request, end)
        return surface[kind], (data, terrain, water), (ct.c_int32 * 1024)()
    if kind == b"P":
        if count != 844 or len(request) != PAIR.size + 4 * count:
            raise ValueError("invalid spawn request")
        cells = (ct.c_int32 * count).from_buffer_copy(request, PAIR.size)
        return spawn, (cells,), (ct.c_int32 * 3)()
    if kind == b"A":
        start = PAIR.size + ROAD.size
        if not 1 <= count <= MAX_ROAD_CELLS or len(request) != start + 4 * count:
            raise ValueError("invalid road request")
        params = (ct.c_int32 * 4).from_buffer_copy(request, PAIR.size)
        costs = (ct.c_int32 * count).from_buffer_copy(request, start)
        scratch = (ct.c_int32 * (5 * count))()
        return roads, (params, costs, scratch), (ct.c_int32 * (count + 1))()
    raise ValueError("unknown batch request")


def _simulation_request(request, functions, resident, floors):
    _, index, header, size, words = SIM_FRAME.unpack_from(request)
    if (index >= len(functions) or not 1 <= header <= 1024 or not 1 <= size <= MAX_SIM_WORDS
            or not 1 <= words <= MAX_SIM_WORDS or len(request) != SIM_FRAME.size + (header + size) * 4):
        raise ValueError("invalid simulation packet")
    params = (ct.c_int32 * header).from_buffer_copy(request, SIM_FRAME.size)
    rows = (ct.c_int32 * size).from_buffer_copy(request, SIM_FRAME.size + header * 4)
    args = (params, rows)
    if SIMULATION[index] == "ws_window_v1":
        args += (resident,)
    elif SIMULATION[index] == "ws_execution_v1":
        args += (floors,)
    return functions[index], args, (ct.c_int32 * words)()


def _resident_hours(fn, trap, params, rows, output):
    """One transport frame, one unchanged soc_energy invocation per resident row."""
    count = params[4]
    if (params[:2] != [0, 2] or params[3] != 0 or not 1 <= count <= RESIDENT_WINDOW
            or len(rows) != count * RESIDENT_WORDS or len(output) != len(rows)):
        raise ValueError("invalid resident energy frame")
    record = ct.c_int32 * RESIDENT_WORDS
    stride = ct.sizeof(record)
    for offset in range(0, count * stride, stride):
        status = fn(params, 4, record.from_buffer(rows, offset), RESIDENT_WORDS,
                    record.from_buffer(output, offset), RESIDENT_WORDS)
        error = trap()
        if status or error:
            raise RuntimeError(f"Blood resident energy failed (trap={error}, status={status})")


def _serve(pipe, *, require_full=False):
    lib = ct.CDLL(str(LIBRARY))
    sample = getattr(lib, EXPORT.decode("ascii"))
    # Generated ws_terrain.h uses a pointer and element count per slice.
    sample.argtypes = [
        ct.c_int64, ct.c_int64, ct.c_uint64, ct.c_uint64, ct.c_int64,
        ct.POINTER(ct.c_int64), ct.c_size_t, ct.POINTER(ct.c_int32), ct.c_size_t,
        ct.POINTER(ct.c_int32), ct.c_size_t,
    ]
    sample.restype = ct.c_int32
    # The previous DLL remains usable for ordinary terrain-only requests.
    def bind(name, *types):
        fn = getattr(lib, name, None)
        if fn is not None:
            fn.argtypes = [t for scalar in types for t in (ct.POINTER(scalar), ct.c_size_t)]
            fn.restype = ct.c_int32
        return fn

    potential = bind("ws_potential_v1", ct.c_int32, ct.c_int32, ct.c_int32)
    sparse = bind("ws_sparse_v1", ct.c_int64, ct.c_int32, ct.c_int32, ct.c_int32)
    resources = bind("ws_resources_v1", ct.c_int32, ct.c_int32, ct.c_int64)
    surface = {
        version: bind(name, ct.c_int64, ct.c_int32, ct.c_int32, ct.c_int32)
        for version, name in ((b"T", "ws_surface_v1"), (b"U", "ws_surface_v2"))
    }
    spawn = bind("ws_spawn_v1", ct.c_int32, ct.c_int32)
    sites = bind("ws_sites_v1", ct.c_int32, ct.c_int32, ct.c_int32)
    detailed = bind("ws_sites_v2", ct.c_int32, ct.c_int32, ct.c_int32)
    simulation = [bind(name, *([ct.c_int32] * (4 if name in ("ws_window_v1", "ws_execution_v1") else 3)))
                  for name in SIMULATION]
    mesh = bind("ws_view_v1", ct.c_double, ct.c_float)
    # A worker serves just one world. Blood maintains packed actor coordinates in
    # this bounded native allocation across calls, never references to Python actors.
    resident = (ct.c_int32 * (1 + 3 * MAX_ACTORS))()
    floors = (ct.c_int32 * (128 * 1028))()  # dimensions, wall counts and 256 rectangles per slot
    # Fixed header, words per row, extra output words, maximum rows.
    kernels = {
        b"C": (bind("ws_construction", *([ct.c_int32] * 3)), 4, 1, 2, 1024),
        b"E": (bind("ws_entities_v1", *([ct.c_int32] * 3)), 48, 5, 0, 1024),
        b"N": (bind("ws_activity_v1", *([ct.c_int32] * 3)), 2, 3, 0, MAX_ACTORS),
        b"I": (bind("ws_interior_v1", *([ct.c_int32] * 3)), 8, 4, 0, 256),
    }
    roads = bind("ws_roads_v1", ct.c_int32, ct.c_int32, ct.c_int32, ct.c_int32)
    worksite = bind("ws_worksite", ct.c_int32, ct.c_int32, ct.c_int32)
    frontages = bind("ws_frontages", ct.c_int32, ct.c_uint8, ct.c_int32, ct.c_int32)
    trap = lib.blood_last_trap_code
    trap.argtypes = []
    trap.restype = ct.c_int32
    nodes = (ct.c_int32 * (45 * 45 * 11))()
    with pipe:
        if require_full and any(fn is None for fn in (
                potential, sparse, resources, *surface.values(), spawn, sites, roads, worksite, frontages,
                detailed, mesh, *simulation[:len(PREVIEW_KERNELS)], *(k[0] for k in kernels.values()))):
            # Reject a previous prototype before the preview opens a database.
            pipe.send_bytes(b"!" * len(EXPORT))
            return
        pipe.send_bytes(EXPORT)
        while True:
            try:
                request = pipe.recv_bytes(PAIR.size + ROAD.size + MAX_ROAD_CELLS * 4)
            except EOFError:
                return
            lake_grid = request[:1] == b"L"
            site_grid = lake_grid or request[:1] == b"H"
            if not site_grid and request[:1] != b"G":
                if request[:1] == b"V":
                    count, remainder = divmod(len(request) - 1, 64)
                    if not 1 <= count <= MAX_QUADS or remainder:
                        raise ValueError("invalid vertex batch")
                    fn = mesh
                    inputs = ((ct.c_double * (8 * count)).from_buffer_copy(request, 1),)
                    output = (ct.c_float * (24 * count))()
                elif request[:1] == b"M":
                    fn, inputs, output = _simulation_request(request, simulation, resident, floors)
                else:
                    fn, inputs, output = _batch_request(request, nodes, sparse, resources, surface, spawn,
                                                        roads, worksite, frontages, kernels)
                if fn is None:
                    raise RuntimeError("Rebuild ws_terrain.dll for the requested batch")
                if (fn is simulation[SIMULATION.index("ws_society_v1")] and len(inputs[0]) == 5
                        and inputs[0][0] == 0):
                    start = perf_counter_ns()
                    _resident_hours(fn, trap, *inputs, output)
                    elapsed = perf_counter_ns() - start
                else:
                    args = [arg for buf in (*inputs, output) for arg in (buf, len(buf))]
                    start = perf_counter_ns()
                    status = fn(*args)
                    error = trap()
                    elapsed = perf_counter_ns() - start
                    if error or status:
                        raise RuntimeError(f"Blood {fn.__name__} failed (trap={error}, status={status})")
                if fn is simulation[SIMULATION.index("ws_outdoor_v1")] and len(output) == 5002:
                    probes, length = output[0], output[1]
                    if not 0 <= probes <= 4000 or not 0 <= length <= 1000:
                        raise ValueError("invalid outdoor counts")
                    raw = memoryview(output).cast("B")
                    packed = bytes(raw[:(2+probes)*4]) + bytes(raw[4002*4:(4002+length)*4])
                else:
                    packed = bytes(output)
                pipe.send_bytes(DURATION.pack(elapsed) + packed)
                continue
            request = memoryview(request)[1:]
            *grid, count = GRID.unpack_from(request)
            validate_grid(*grid)
            if count > (SITE_WATER + LAKE_WORDS if lake_grid else SITE_WATER if site_grid else MAX_WATER):
                raise ValueError("drainage table capacity exceeded")
            end = len(request) - count * 4
            words, remainder = divmod(end - GRID.size, 8)
            if not 14 * 8 <= words <= MAX_WORDS or remainder:
                raise ValueError("invalid terrain table length")
            data = (ct.c_int64 * words).from_buffer_copy(request, GRID.size)
            output = (ct.c_int32 * (grid[2] * grid[3] * STRIDE))()
            start = perf_counter_ns()
            status = sample(*grid, data, words, nodes, len(nodes), output, len(output))
            error = trap()
            elapsed = perf_counter_ns() - start
            if error or status:
                raise RuntimeError(f"Blood sample failed (trap={error}, status={status})")
            if count:
                project = detailed if lake_grid else sites if site_grid else potential
                if project is None:
                    raise RuntimeError("Rebuild ws_terrain.dll for the requested planning grid")
                water = (ct.c_int32 * count).from_buffer_copy(request, end)
                scores = (ct.c_int32 * (SITE_WORDS if site_grid else POTENTIAL_WORDS))()
                start = perf_counter_ns()
                status = project(output, len(output), water, len(water), scores, len(scores))
                error = trap()
                elapsed += perf_counter_ns() - start
                if error or status:
                    raise RuntimeError(f"Blood potential failed (trap={error}, status={status})")
                output = scores
            pipe.send_bytes(DURATION.pack(elapsed) + bytes(output))


def _sample(pipe, generator, x, y, width, height, step, *, water=None, sites=False):
    grid = x, y, width, height, step
    validate_grid(*grid)
    if generator.version not in (8, 9):
        raise ValueError("only WORLDGEN 8 and 9 share this sampling contract")
    count = len(water) if water is not None else 0
    if sites and water is None:
        raise ValueError("settlement grids require prepared drainage")
    limit, stride = (SITE_WATER, 7) if sites else (MAX_WATER, 5)
    extra_words = LAKE_WORDS if sites == 2 else 0
    if water is not None and ((width, height, step) != (128, 128, 1)
                              or not 128 <= count - extra_words <= limit or (count - extra_words - 128) % stride):
        raise ValueError("expected 128x128 terrain, 8x8 drainage pairs and complete channel segments")
    data = build_tables(generator, *grid)
    if len(data) > MAX_WORDS:
        raise ValueError("terrain table capacity exceeded")
    extra = Struct(f"={count}i").pack(*water) if count else b""
    pipe.send_bytes((b"L" if sites == 2 else b"H" if sites else b"G") + GRID.pack(*grid, count) + data.tobytes() + extra)
    words = POTENTIAL_WORDS if water is not None else width * height * STRIDE
    if sites:
        words = SITE_WORDS
    reply = receive(pipe, DURATION.size + words * 4)
    elapsed, = DURATION.unpack_from(reply)
    values = memoryview(reply)[DURATION.size:].cast("i")
    if water is not None:
        return values, elapsed
    provinces = values[8::STRIDE]
    if min(provinces) < 0 or max(provinces) >= len(PROVINCES):
        raise ValueError("invalid landform province")
    return SampleGrid(*grid, values, elapsed)


class TerrainClient:
    def __init__(self, pipe):
        self.pipe = pipe

    def __call__(self, *args, **kwargs):
        return _sample(self.pipe, *args, **kwargs)

    def _exchange(self, packet, words, *, outdoor=False):
        # All live kernels share an untagged pipe. A late path reply
        # could fit the next NPC query, so retire the connection on failure.
        try:
            self.pipe.send_bytes(packet)
            if outdoor:
                if not self.pipe.poll(5):
                    raise TimeoutError("outdoor planning timeout")
                reply = self.pipe.recv_bytes(DURATION.size + words * 4)
                if len(reply) < DURATION.size + 8 or len(reply) % 4:
                    raise ValueError("truncated outdoor frame")
                v = memoryview(reply)[DURATION.size:].cast("i")
                if (len(v) < 2 or not 0 <= v[0] <= 4000 or not 0 <= v[1] <= 1000
                        or len(v) != 2 + v[0] + v[1]):
                    raise ValueError("invalid outdoor response")
                full = bytearray(5002 * 4)
                view = memoryview(full).cast("i")
                view[:2+v[0]] = v[:2+v[0]]
                view[4002:4002+v[1]] = v[2+v[0]:]
                return view, DURATION.unpack_from(reply)[0]
            reply = receive(self.pipe, DURATION.size + words * 4)
        except (OSError, RuntimeError, ValueError, EOFError):
            self.pipe.close()
            raise
        return memoryview(reply)[DURATION.size:].cast("i"), DURATION.unpack_from(reply)[0]

    def _integers(self, kind, params, rows, count, extra=0):
        packet = PAIR.pack(kind, count) + params.tobytes() + rows.tobytes()
        return self._exchange(packet, count + extra)

    def mesh(self, data):
        count, remainder = divmod(len(data), 64)
        if not isinstance(data, bytes) or not 1 <= count <= MAX_QUADS or remainder:
            raise ValueError("expected prepared quads")
        values, ns = self._exchange(b"V" + data, count * 24)
        return values.cast("B"), ns

    def simulation(self, name, params, rows, words):
        if (name not in SIMULATION or params.typecode != "i" or rows.typecode != "i"
                or not 1 <= len(params) <= 1024 or not 1 <= len(rows) <= MAX_SIM_WORDS
                or not 1 <= words <= MAX_SIM_WORDS):
            raise ValueError("invalid native simulation buffers")
        header = SIM_FRAME.pack(b"M", SIMULATION.index(name), len(params), len(rows), words)
        return self._exchange(header + params.tobytes() + rows.tobytes(), words,
                              outdoor=name == "ws_outdoor_v1" and words == 5002)

    def entities(self, samples, species):
        if (samples.typecode != "i" or species.typecode != "i" or len(samples) != 48
                or not 5 <= len(species) <= 5120 or len(species) % 5):
            raise ValueError("expected 16 habitat probes and up to 1024 species")
        values, ns = self._integers(b"E", samples, species, len(species) // 5)
        if min(values) < 0 or max(values) > 100:
            raise ValueError("invalid species suitability")
        return values, ns

    def construction(self, width, height, landing, split, cells):
        count = width * height
        if (not 3 <= width <= 32 or not 3 <= height <= 32 or not 0 <= landing < count
                or not -1 <= split < width or cells.typecode != "i" or len(cells) != count
                or min(cells) < 0 or max(cells) > 31 or cells[landing] & 12 != 12):
            raise ValueError("expected a bounded building footprint")
        params = array("i", (width, height, landing, split))
        values, ns = self._integers(b"C", params, cells, count, 2)
        if (min(values[:2]) < -1 or max(values[:2]) >= count or min(values[2:]) < 0
                or max(values[2:]) > 65535):
            raise ValueError("invalid construction output")
        return values, ns

    def interior(self, params, rects):
        if (params.typecode != "i" or rects.typecode != "i" or len(params) != 8
                or not 4 <= len(rects) <= 1024 or len(rects) % 4 or not 0 <= params[7] <= len(rects) // 4):
            raise ValueError("invalid interior path geometry")
        packet = PAIR.pack(b"I", len(rects) // 4) + params.tobytes() + rects.tobytes()
        values, ns = self._exchange(packet, 361)
        if not -1 <= values[0] <= 179:
            raise ValueError("invalid interior path length")
        return values, ns

    def activity(self, near, far, positions):
        if (not 0 <= near <= far <= 256 or positions.typecode != "i"
                or not 3 <= len(positions) <= MAX_ACTORS * 3 or len(positions) % 3):
            raise ValueError("invalid NPC window")
        values, ns = self._integers(b"N", array("i", (near, far)), positions, len(positions) // 3)
        if min(values) < 0 or max(values) > 2:
            raise ValueError("invalid NPC tier")
        return values, ns

    def sparse(self, generator, points):
        if generator.version not in (8, 9) or not 1 <= len(points) <= MAX_POINTS:
            raise ValueError("expected 1..2048 v8 or v9 positions")
        xs, ys = zip(*points)
        x, y = min(xs), min(ys)
        width, height = max(xs) - x + 1, max(ys) - y + 1
        if (max(width, height) > 4096 or min(x, y) < -(10**9) or max(max(xs), max(ys)) > 10**9):
            raise ValueError("sparse coordinates outside the supported area")
        data = build_tables(generator, x, y, width, height, 1)
        if len(data) > MAX_WORDS:
            raise ValueError("terrain table capacity exceeded")
        coords = array("i", (word for p in points for word in p))
        self.pipe.send_bytes(PAIR.pack(b"S", len(data)) + data.tobytes() + coords.tobytes())
        reply = receive(self.pipe, DURATION.size + len(points) * STRIDE * 4)
        elapsed, = DURATION.unpack_from(reply)
        values = memoryview(reply)[DURATION.size:].cast("i")
        if min(values[8::STRIDE]) < 0 or max(values[8::STRIDE]) >= len(PROVINCES):
            raise ValueError("invalid sparse landform province")
        return SparseGrid(x, y, width, height, 1, values, elapsed,
                          {p: i * STRIDE for i, p in enumerate(points)})

    def resources(self, cells, definitions):
        if (len(cells) != 8192 or not 4 <= len(definitions) <= MAX_WORDS
                or cells.typecode != "i" or definitions.typecode != "i"):
            raise ValueError("expected one 32x32 resource chunk and bounded seasonal definitions")
        self.pipe.send_bytes(PAIR.pack(b"R", len(definitions)) + cells.tobytes() + definitions.tobytes())
        reply = receive(self.pipe, DURATION.size + 2048 * 8)
        elapsed, = DURATION.unpack_from(reply)
        return memoryview(reply)[DURATION.size:].cast("q"), elapsed

    def surface(self, data, terrain, hydro, *, detailed=False):
        limit, stride = (SITE_WATER, 7) if detailed else (MAX_WATER, 5)
        if (data.typecode != "q" or terrain.typecode != "i" or hydro.typecode != "i"
                or not 85 <= len(data) <= 4096 or len(terrain) != 1024 * STRIDE
                or not (len(hydro) == 1 and hydro[0] == 0
                        or 128 <= len(hydro) <= limit and (len(hydro) - 128) % stride == 0)):
            raise ValueError("expected surface tables, a 32x32 field grid and optional drainage")
        self.pipe.send_bytes(PAIR.pack(b"U" if detailed else b"T", len(data)) + data.tobytes() + terrain.tobytes() + hydro.tobytes())
        reply = receive(self.pipe, DURATION.size + 1024 * 4)
        elapsed, = DURATION.unpack_from(reply)
        values = memoryview(reply)[DURATION.size:].cast("i")
        if min(values) < 0 or max(values) > (14 if detailed else 13):
            raise ValueError("invalid surface terrain code")
        return values, elapsed

    def spawn(self, cells):
        if (cells.typecode != "i" or len(cells) != 844 or max(abs(cells[0]), abs(cells[1])) > 10**9
                or cells[2] not in (0, 1) or min(cells[3:]) < 0 or max(cells[3:]) > 127):
            raise ValueError("expected a spawn coordinate, center bonus and 29x29 tile flags")
        self.pipe.send_bytes(PAIR.pack(b"P", len(cells)) + cells.tobytes())
        reply = receive(self.pipe, DURATION.size + 3 * 4)
        elapsed, = DURATION.unpack_from(reply)
        flags, reach, score = memoryview(reply)[DURATION.size:].cast("i")
        if flags & ~126 or not 0 <= reach <= 841 or not -250000000 <= score <= 1006:
            raise ValueError("invalid spawn result")
        return (flags, reach, score), elapsed

    def worksite(self, cells, streets):
        n, r = len(cells) // 2, len(streets) // 2
        if (cells.typecode != "i" or streets.typecode != "i" or not 1 <= n <= 4096
                or r > 16384 or len(cells) % 2 or len(streets) % 2):
            raise ValueError("expected bounded worksite and road coordinate pairs")
        self.pipe.send_bytes(PAIR.pack(b"W", n) + cells.tobytes() + streets.tobytes())
        reply = receive(self.pipe, DURATION.size + (3 + n * 12) * 4)
        elapsed, = DURATION.unpack_from(reply)
        values = memoryview(reply)[DURATION.size:].cast("i")
        if min(values[:3]) < 0 or max(values[:3]) >= n or min(values[3:]) < -2 or max(values[3:]) >= r:
            raise ValueError("invalid worksite index")
        return values, elapsed

    def frontages(self, width, height, grid, starts):
        count = width * height
        if (not isinstance(grid, (bytes, bytearray))
                or not 1 <= width <= 128 or not 1 <= height <= 128 or len(grid) != count
                or max(grid) > 2 or starts.typecode != "i" or not 1 <= len(starts) <= 128
                or min(starts) < 0 or max(starts) >= count):
            raise ValueError("expected a bounded frontage grid and valid starts")
        shape = array("i", (width, height))
        self.pipe.send_bytes(PAIR.pack(b"F", len(starts)) + shape.tobytes() + bytes(grid) + starts.tobytes())
        reply = receive(self.pipe, DURATION.size + len(starts) * FRONTAGE_STRIDE * 4)
        elapsed, = DURATION.unpack_from(reply)
        values = memoryview(reply)[DURATION.size:].cast("i")
        paths = []
        for i, start in enumerate(starts):
            offset = i * FRONTAGE_STRIDE
            length = values[offset]
            if not 1 <= length < FRONTAGE_STRIDE:
                raise ValueError("invalid frontage length")
            path = values[offset + 1:offset + 1 + length]
            if path[0] != start or min(path) < 0 or max(path) >= count:
                raise ValueError("invalid frontage indices")
            paths.append(path)
        return paths, elapsed

    def roads(self, width, height, start, goal, costs):
        count = width * height
        if (not 1 <= width <= 512 or not 1 <= height <= 512 or not 0 <= start < count
                or not 0 <= goal < count or costs.typecode != "i" or len(costs) != count
                or min(costs) < 0 or max(costs) > 1024):
            raise ValueError("expected a bounded road cost grid with valid endpoints")
        params = ROAD.pack(width, height, start, goal)
        self.pipe.send_bytes(PAIR.pack(b"A", count) + params + costs.tobytes())
        reply = receive(self.pipe, DURATION.size + (count + 1) * 4)
        elapsed, = DURATION.unpack_from(reply)
        values = memoryview(reply)[DURATION.size:].cast("i")
        length = values[0]
        if not 0 <= length <= count:
            raise ValueError("invalid path length")
        path = list(values[1:1 + length])
        if path and (path[0] != start or path[-1] != goal or min(path) < 0 or max(path) >= count):
            raise ValueError("invalid path indices")
        return path, elapsed


@contextmanager
def terrain_worker(*, require_full=False):
    if not LIBRARY.is_file():
        raise FileNotFoundError(f"Build {LIBRARY} first (see docs/handoffs/BLOOD_TERRAIN.md)")
    serve = _serve
    if require_full:
        from functools import partial
        serve = partial(_serve, require_full=True)
    with worker_pipe(serve, EXPORT) as host:
        yield TerrainClient(host)
