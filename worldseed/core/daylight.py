"""Fixed-point ground intersections and local threat response. No persistent state."""
from array import array
from functools import lru_cache
from pathlib import Path
import ctypes as ct
import sys

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = (ROOT if getattr(sys, 'frozen', False) else
           ROOT.parent / 'build' / 'blood-daylight') / 'ws_daylight.dll'


@lru_cache(maxsize=1)
def native():
    if sys.platform != 'win32' or not LIBRARY.is_file():
        return None
    try:
        lib = ct.CDLL(str(LIBRARY))
        for fn, count in ((lib.ws_rays_v1, 3), (lib.ws_watch_v1, 2)):
            fn.argtypes = [ct.c_void_p, ct.c_size_t] * count
            fn.restype = ct.c_int32
        return lib
    except (OSError, AttributeError):
        return None


def _batch(fn, count, *inputs):
    result = array('i', [0]) * count
    # Keep the typed arrays alive through the entire foreign call.
    if fn(*(v for buf in (*inputs, result) for v in buf.buffer_info())):
        raise ValueError('Invalid daylight batch')
    return result


def reference(sun, blockers):
    dx, dy, altitude, direct, cloud = sun
    height = max(350, altitude)
    sx, sy = abs(dx)*900//height, dy*860//height+96
    sign = -1 if dx < 0 else 1  # Blood divides signed integers toward zero.
    out = array('i')
    for j in range(0, len(blockers), 3):
        low, high, density = blockers[j:j+3]
        out.extend((sign*(low*sx//1024), low*sy//1024, sign*(high*sx//1024), high*sy//1024,
                    density*direct//1024, 280+(high-low)*(1120-height+cloud)//1024))
    return out


def rays(sun, blockers):
    lib = native()
    if not lib or not blockers:
        return reference(sun, blockers)
    if not isinstance(blockers, array) or blockers.typecode != 'i':
        raise TypeError('Expected packed int32 blockers')
    return _batch(lib.ws_rays_v1, len(blockers)*2, array('i', sun), blockers)


def responses(rows, reference_decisions):
    lib = native()
    if not lib or not rows or len(rows) > 16:
        return reference_decisions(rows)
    return _batch(lib.ws_watch_v1, len(rows), array('i', (v for row in rows for v in row)))
