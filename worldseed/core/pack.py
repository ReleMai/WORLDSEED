"""Bounded, integer weight and endurance modifiers for player actions."""
from functools import lru_cache
import ctypes as ct

from .daylight import native


def reference(percent, endurance):
    return (max(320, 1000 - 6*max(0, percent-50)),
            max(50, 100 - 4*max(0, endurance-5)))


@lru_cache(maxsize=512)
def modifiers(percent, endurance):
    if not 0 <= percent <= 200 or not 0 <= endurance <= 20:
        raise ValueError("Invalid load or endurance")
    lib = native()
    routine = getattr(lib, "ws_pack_v1", None)
    if not routine:
        return reference(percent, endurance)
    pair = ct.c_int32 * 2
    values, result = pair(percent, endurance), pair()
    routine.argtypes = [ct.c_void_p, ct.c_size_t]*2
    routine.restype = ct.c_int32
    if routine(values, 2, result, 2):
        raise ValueError("Bad pack kernel input")
    return tuple(result)
