"""Single-request-at-a-time Blood harness. Only the benchmark child loads the DLL."""
from __future__ import annotations

from array import array
from contextlib import contextmanager
import ctypes as ct
from functools import partial
import multiprocessing
from multiprocessing.connection import Connection
from pathlib import Path
from struct import Struct
from time import perf_counter_ns


LIBRARY = Path(__file__).resolve().parents[2] / "build" / "blood-flow" / "ws_flow.dll"
MAX_CELLS = 65536
GRID = Struct("=II")
DURATION = Struct("=Q")
READY = b"ws_assign_flow_v1"


def _count(width: int, height: int) -> int:
    if width <= 0 or height <= 0 or width * height > MAX_CELLS:
        raise ValueError("flow grid must have 1 to 65536 cells")
    return width * height


def _serve(pipe: Connection) -> None:
    # Matches the generated ws_flow.h. Each slice takes a pointer and element count.
    lib = ct.CDLL(str(LIBRARY))
    assign = getattr(lib, READY.decode("ascii"))
    assign.argtypes = [ct.c_uint64, ct.c_uint64] + [ct.POINTER(ct.c_int32), ct.c_size_t] * 4
    assign.restype = ct.c_int32
    trap = lib.blood_last_trap_code
    trap.argtypes = []
    trap.restype = ct.c_int32
    with pipe:
        pipe.send_bytes(READY)
        while True:
            try:
                request = pipe.recv_bytes(GRID.size + 12 * MAX_CELLS)
            except EOFError:
                return
            width, height = GRID.unpack_from(request)
            count = _count(width, height)
            if len(request) != GRID.size + 12 * count:
                raise ValueError("invalid flow input length")
            buffer = ct.c_int32 * count
            elevation, filled, parent = (
                buffer.from_buffer_copy(request, GRID.size + offset * count)
                for offset in (0, 4, 8)
            )
            output = buffer()
            start = perf_counter_ns()
            status = assign(width, height, elevation, count, filled, count, parent, count, output, count)
            error = trap()
            elapsed = perf_counter_ns() - start
            if error or status:
                raise RuntimeError(f"Blood flow failed (trap={error}, status={status})")
            pipe.send_bytes(DURATION.pack(elapsed) + bytes(output))


def _receive(pipe: Connection, size: int) -> bytes:
    if not pipe.poll(5):
        raise TimeoutError("Blood worker did not respond within five seconds")
    try:
        reply = pipe.recv_bytes(size)
    except (OSError, EOFError) as exc:
        raise RuntimeError("Blood worker exited or exceeded the response limit") from exc
    if len(reply) != size:
        raise ValueError("incomplete Blood worker reply")
    return reply


def _assign(pipe, elevation, filled, parent, width, height):
    count = _count(width, height)
    inputs = (elevation, filled, parent)
    if any(len(values) != count for values in inputs):
        raise ValueError("flow inputs must match the grid size")
    # array rejects integers outside the ABI range instead of silently wrapping.
    pipe.send_bytes(GRID.pack(width, height) + b"".join(array("i", v).tobytes() for v in inputs))
    reply = _receive(pipe, DURATION.size + count * 4)
    elapsed, = DURATION.unpack_from(reply)
    flow = array("i", reply[DURATION.size:]).tolist()
    if min(flow) < -1 or max(flow) >= count:
        raise ValueError("out-of-range downstream index")
    return flow, elapsed


@contextmanager
def flow_worker():
    """Keep one worker warm. Never time a Python fallback as a Blood result."""
    if not LIBRARY.is_file():
        raise FileNotFoundError(f"Build {LIBRARY} first (see docs/handoffs/BLOOD_FLOW.md)")
    if array("i").itemsize != 4:
        raise RuntimeError("the prototype requires 32-bit C int")
    context = multiprocessing.get_context("spawn")
    host, child = context.Pipe()
    process = context.Process(target=_serve, args=(child,))
    process.start()
    child.close()
    try:
        if _receive(host, len(READY)) != READY:
            raise RuntimeError("unexpected Blood flow ABI")
        yield partial(_assign, host)
    finally:
        host.close()
        process.join(1)
        if process.is_alive():
            process.kill()
            process.join()
        process.close()
