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
        for symbol, count in (('ws_sight_v1',3),('ws_mood_v1',2),('ws_pull_v2',2),('ws_wheel_band_v1',2),
                              ('ws_charge_v1',2),('ws_charge_v2',2),('ws_charcoal_v1',2),
                              ('ws_smith_finish_v1',2),('ws_strike_v1',2)):
            fn = getattr(lib,symbol,None)
            if fn:
                fn.argtypes = [ct.c_void_p,ct.c_size_t]*count
                fn.restype = ct.c_int32
        if hasattr(lib, 'ws_kiln_v1'):
            lib.ws_kiln_v1.argtypes = [ct.c_void_p, ct.c_size_t]*3
            lib.ws_kiln_v1.restype = ct.c_int32
        if hasattr(lib, 'ws_hearing_v1'):
            lib.ws_hearing_v1.argtypes = [ct.c_void_p, ct.c_size_t]*2
            lib.ws_hearing_v1.restype = ct.c_int32
        if hasattr(lib, 'ws_fuel_v1'):
            lib.ws_fuel_v1.argtypes = [ct.c_void_p, ct.c_size_t]*2
            lib.ws_fuel_v1.restype = ct.c_int32
        for name in ("ws_draft_v1", "ws_stream_v1"):
            if hasattr(lib,name):
                getattr(lib,name).argtypes = [ct.c_void_p, ct.c_size_t]*2
                getattr(lib,name).restype = ct.c_int32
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


def kiln_reference(hot, end, rows):
    return tuple(0 if elapsed < hot else 1 if elapsed < end else 2 + (roll < risk)
                 for elapsed, risk, roll in rows)


def kiln_phases(hot, end, rows):
    fn = getattr(native(), 'ws_kiln_v1', None)
    if not rows or not fn:
        return kiln_reference(hot, end, rows)
    return tuple(_batch(fn, len(rows), array('i', (hot,end)),
                        array('i', (v for row in rows for v in row))))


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


def pull_reference(speed, angle, skill):
    load = max(0,13-3*skill//2)
    return (speed+5,angle-5,59, speed,angle,55, speed-10,angle+8,50, 100*load,1+load//4)


def pull_settings(speed, angle, skill):
    """Return three sets of targets and the drag in milli-rpm per ring and per ms."""
    if not (10 <= speed <= 95 and 5 <= angle <= 82 and 0 <= skill <= 12):
        raise ValueError("Invalid throwing parameters")
    fn = getattr(native(), "ws_pull_v2", None)
    if fn:
        return tuple(_batch(fn,11,array("i",(speed,angle,skill))))
    return pull_reference(speed,angle,skill)


def _ease(ms, duration):
    u = min(1000,ms*1000//duration)
    return (u*u*(3000-2*u)+500000)//1000000


def _sweep(ms, span, reverse):
    x = (ms+span//2) % (2*span)
    value = 2*_ease(min(x,2*span-x),span)-1000
    return -value if reverse%2 else value


def wheel_band_reference(ms, skill, key, start, end, age):
    """Ease the stage speed separately so crossing a seam never resets the swing."""
    w = _ease(age,max(600,abs(end-start)//8))
    base = (start*(1000-w)+end*w+500)//1000
    a = _sweep(ms,1500+(key//8%16)*20+skill*40,key)
    b = _sweep(ms,2600+(key//128%16)*52+skill*60,key//2)
    c = _sweep(ms,740+(key//2048%16)*18+skill*20,key//4)
    center = base + (8*a+4*b+2*c)*(100-4*skill)//100
    return base, max(5000,min(95000,center))


def wheel_band(ms, skill, key, start, end, age):
    """Return the underlying stage speed and the live target, both in milli-rpm."""
    if not (0 <= age <= ms <= 2_000_000_000 and 0 <= skill <= 12 and 0 <= key <= 32767
            and 0 <= start <= 100000 and 0 <= end <= 100000):
        raise ValueError("Invalid wheel motion")
    fn = getattr(native(), "ws_wheel_band_v1", None)
    if fn:
        return tuple(_batch(fn,2,array("i",(ms,skill,key,start,end,age))))
    return wheel_band_reference(ms,skill,key,start,end,age)


def mood_reference(rows):
    return tuple(min(15,max(-20,sum(row))) for row in rows)


def mood_effects(rows):
    fn = getattr(native(), 'ws_mood_v1', None)
    if not rows or not fn or len(rows)>128:
        return mood_reference(rows)
    return tuple(_batch(fn,len(rows),array('i',(n for row in rows for n in row))))


@lru_cache(maxsize=3)
def _patches(width,height):
    return tuple((x,y,x+500,y+500) for y in range(0,height-499,500) for x in range(0,width-499,500))


@lru_cache(maxsize=8192)
def _edges(x,y,mask):
    result = []
    while mask:
        bit = mask & -mask
        n = bit.bit_length()-1
        mask -= bit
        q,k = divmod(n-5,4) if n>=5 else (n-1,0)
        a,b = x+q//2*250+k//2*125,y+q%2*250+k%2*125
        size = 125 if n>=5 else 250
        result.append((a,b,a+size,b+size))
    return tuple(result)


def floor_sight(width,height,walls,px,py):
    fn = getattr(native(), 'ws_sight_v1', None)
    if (not fn or not 0<width<=40000 or not 0<height<=40000 or
            width<500 or height<500 or width*height>4096*250000 or
            not 0<=px<=width or not 0<=py<=height or len(walls)>256 or
            any(not (0<=x<u<=40000 and 0<=y<v<=40000) for x,y,u,v in walls)):
        return None
    cells = _patches(width,height)
    flags = _batch(fn,len(cells),array('i',[px,py,width,height]),
                   array('i',(v for wall in walls for v in wall)))
    result = []
    for cell,mask in zip(cells,flags):
        if mask == 1:
            result.append(cell)
        elif mask:
            result.extend(_edges(*cell[:2],mask))
    return result
