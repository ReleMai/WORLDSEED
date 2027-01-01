"""Bounded live adapters for building plans, harvesting, watches and counter orders."""
from array import array
from contextlib import ExitStack, contextmanager
from functools import lru_cache
from unittest.mock import patch


@contextmanager
def town_batches(client, verify=False):
    from worldseed.systems import field_orders, market_counter, trade_interiors, watch_duty
    from worldseed.systems import beast_alarm
    decisions = beast_alarm.decisions
    stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0)
    rank, costs = field_orders.rank, trade_interiors.placement_scores
    phase, limits = watch_duty.phase, market_counter.line_limits

    def run(mode, rows, original, args):
        nonlocal client
        count = len(rows)
        if client is not None and 0 < count <= 40000:
            try:
                data = array('i', (x for row in rows for x in row))
                values, ns = client.simulation('ws_industry_v1', array('i',[mode,count]), data, count)
                result = list(values)
                if len(result) != count or min(result) < 0:
                    raise ValueError("Malformed town response")
            except (TypeError,ValueError,OverflowError,EOFError,OSError,RuntimeError):
                stats['errors'] += 1
                if verify:
                    raise
                client = None
            else:
                if verify:
                    if original(*args) != result:
                        raise AssertionError(f"Town operation {mode} differs from Python")
                    stats['verified'] += 1
                stats['dll_ns'] += ns
                stats['batches'] += 1
                return result
        stats['fallback'] += 1
        return original(*args)

    def placement(rows):
        rows = tuple(rows)
        inputs = [(abs(x-u),abs(y-v),w,d) for x,y,u,v,w,d in rows]
        return run(7,inputs,costs,(rows,))

    def route(x,y,points):
        points = tuple(points)
        return run(8,[(abs(px-x),abs(py-y)) for px,py in points],rank,(x,y,points))

    def watches(rows):
        return [phase(*row) for row in rows]

    @lru_cache(maxsize=4)
    def daily(duty):
        # A periodic table avoids crossing the worker pipe for each NPC tick.
        rows = [(m,duty,0) for m in range(1440)]
        return run(9,rows,watches,(rows,))

    def shift(minute,duty,offset=0):
        if duty not in (0,1,2,3):
            return phase(minute,duty,offset)
        base = daily(duty)[minute%1440]
        return base if duty == 0 else (base+offset) % (4 if duty==3 else 3)

    def orders(rows):
        rows = tuple(rows)
        return run(10,rows,limits,(rows,))

    def respond(rows):
        rows = tuple(rows)
        return run(11,rows,decisions,(rows,)) if rows else []

    with ExitStack() as stack:
        for mod,name,func in ((trade_interiors,'placement_scores',placement),
                              (field_orders,'rank',route),(watch_duty,'phase',shift),
                              (market_counter,'line_limits',orders),
                              (beast_alarm,'decisions',respond)):
            stack.enter_context(patch.object(mod,name,func))
        yield stats
