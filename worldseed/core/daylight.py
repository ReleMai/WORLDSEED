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
        if hasattr(lib, 'ws_hearing_v1'):
            lib.ws_hearing_v1.argtypes = [ct.c_void_p, ct.c_size_t]*2
            lib.ws_hearing_v1.restype = ct.c_int32
        if hasattr(lib, 'ws_fuel_v1'):
            lib.ws_fuel_v1.argtypes = [ct.c_void_p, ct.c_size_t]*2
            lib.ws_fuel_v1.restype = ct.c_int32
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


def fuel_reference(rows):
    out = array('i')
    for j in range(0,len(rows),3):
        left,capacity,tail = rows[j:j+3]
        out.append(1000 if left>=capacity else 240+760*left//capacity if left>0
                   else 160*max(0,tail+left)//tail)
    return out


def fuel_levels(rows):
    if not isinstance(rows,array) or rows.typecode!='i' or len(rows)%3 or len(rows)>12288:
        raise ValueError('Expected bounded fuel triples')
    if any(not 1<=v<=100000 for v in rows[1::3]) or any(not 1<=v<=1440 for v in rows[2::3]):
        raise ValueError('Invalid fuel capacity or ember duration')
    fn = getattr(native(),'ws_fuel_v1',None)
    return _batch(fn,len(rows)//3,rows) if fn and rows else fuel_reference(rows)


def hearing_reference(rows):
    return array('i', (int(d <= r*r) for d, r in rows))


def hearing(rows):
    lib = native()
    if not rows or not hasattr(lib, 'ws_hearing_v1') or len(rows)>64:
        return hearing_reference(rows)
    return _batch(lib.ws_hearing_v1, len(rows), array('i', (n for pair in rows for n in pair)))
