"""One market batch per decision phase, before any stock or population mutation."""
from array import array
from contextlib import ExitStack, contextmanager
from unittest.mock import patch

from worldseed.systems.regional_markets import calculate, BIDS, HARDSHIP, MANIFEST, WORKMANSHIP, RELIEF, CHARTER, SOURCING, FREIGHT, EXPORT, SAIL, HANDLING, SEAWATCH, RESCUE


@contextmanager
def markets_batches(sim, client, verify=False):
    stats = dict.fromkeys(('batches', 'verified', 'errors', 'fallback', 'dll_ns',
                           'bids', 'hardship', 'competition', 'manifest', 'workmanship', 'relief', 'charter', 'sourcing', 'freight', 'export', 'sail', 'handling', 'seawatch', 'rescue'), 0)
    disabled = False

    def resolve(mode, rows):
        nonlocal disabled
        if not rows:
            return ()
        rows = list(rows)
        width = 6 if mode == SEAWATCH else 2 if mode in (BIDS, RELIEF, SOURCING, FREIGHT, EXPORT, SAIL, HANDLING, RESCUE) else 1
        if (disabled or (mode == MANIFEST and len(rows) > 64) or len(rows) * len(rows[0]) > 240000
                or any(type(n) is not int or not -100 <= n <= 1000000 for row in rows for n in row)):
            stats['fallback'] += 1
            return calculate(mode, rows)
        try:
            buf = array('i', (n for row in rows for n in row))
            reply, ns = client.simulation('ws_markets_v1', array('i', [mode]), buf, len(rows)*width)
            result = tuple(reply)
            if len(result) != len(rows)*width or any(type(n) is not int for n in result):
                raise ValueError('invalid regional response')
            if mode == MANIFEST:
                if (sum(result) > rows[0][-2] or sum(q*r[2] for q,r in zip(result, rows)) > rows[0][-1]):
                    raise ValueError('unfunded or overweight cargo')
            for i, row in enumerate(rows):
                if mode == BIDS:
                    qty, score = result[2*i:2*i+2]
                    limit = min((row[0]-max(row[1:3]))//2, max(row[1], row[4])-row[3],
                                row[7], row[8]//row[6])
                    valid = (0 <= qty <= max(0, limit) and 0 <= score <= 1000000000
                             and bool(qty) == bool(score) and (not qty or row[6] > row[5]))
                elif mode == MANIFEST:
                    valid = 0 <= result[i] <= min(row[0], row[1])
                elif mode == EXPORT:
                    qty, score = result[2*i:2*i+2]
                    valid = (0 <= qty <= min(*row[:3], row[5]//row[4]) and 0 <= score <= 1000000000
                             and bool(qty) == bool(score) and (not qty or row[4] > row[3]))
                elif mode == HANDLING:
                    count, speed = result[2*i:2*i+2]
                    lift = 12000 + 4000*min(20, row[0])
                    valid = (0 <= count <= row[6] and count*max(1, row[4]) <= max(0, min(lift-row[1], row[2]))
                             and count*max(1, row[5]) <= row[3]
                             and (25 <= speed <= 62 if row[1] <= lift else not speed))
                elif mode == SEAWATCH:
                    duty, rest, meal, drink, power, wage = result[6*i:6*i+6]
                    valid = (duty in (0, 1) and 0 <= rest <= 100
                             and 0 <= meal <= row[8] and 0 <= drink <= row[9]
                             and 0 <= power <= 12*duty and 0 <= wage <= 5*duty)
                elif mode == RESCUE:
                    work, held = result[2*i:2*i+2]
                    valid = (held == int(not row[6] or row[1] >= (45 if row[7] else 55) or not row[2])
                             and (work == 0 if held else 10*row[0] <= work <= 116*row[0]))
                elif mode == SAIL:
                    work, held = result[2*i:2*i+2]
                    valid = (held == int(not row[6] or row[1] >= 55 or not row[2])
                             and (work == 0 if held else 15*row[0] <= work <= 115*row[0]))
                elif mode == FREIGHT:
                    qty, delay = result[2*i:2*i+2]
                    valid = (0 <= qty <= min(row[0], row[1]//row[2]) and bool(qty) == bool(delay)
                             and 0 <= delay <= row[6]*(40+(qty*row[2]+2)//3)
                             and (not qty or (row[3] and row[4] and row[5] < 55)))
                elif mode == HARDSHIP:
                    valid = 0 <= result[i] <= 40
                elif mode == WORKMANSHIP:
                    valid = 10 <= result[i] <= (99 if row[0] >= 9 else 89)
                elif mode == CHARTER:
                    valid = 0 <= result[i] <= 410
                elif mode == SOURCING:
                    qty, score = result[2*i:2*i+2]
                    limit = min(max(0, row[0]-row[1]), row[2], row[5]//row[3], row[6])
                    valid = (0 <= qty <= limit and 0 <= score <= 46200
                             and bool(qty) == bool(score) and (not qty or row[3] <= row[4]))
                elif mode == RELIEF:
                    qty, score = result[2*i:2*i+2]
                    valid = 0 <= qty <= min(*row[:3], row[3]//row[4]) and 0 <= score <= 1000000000
                else:
                    valid = -7 <= result[i] <= 4
                if not valid:
                    raise ValueError('invalid regional decision')
        except (OSError, EOFError, RuntimeError, ValueError, TypeError):
            disabled = True
            stats['errors'] += 1
            if verify:
                raise
            stats['fallback'] += 1
            return calculate(mode, rows)
        if verify:
            if result != calculate(mode, rows):
                raise AssertionError('regional trade or population mismatch')
            stats['verified'] += 1
        stats['batches'] += 1
        stats['dll_ns'] += ns
        stats[('bids', 'hardship', 'competition', 'manifest', 'workmanship', 'relief', 'charter', 'sourcing', 'freight', 'export', 'sail', 'handling', 'seawatch', 'rescue')[mode]] += len(rows)
        return result

    with ExitStack() as scope:
        for name in ('economy', 'migration', 'factions'):
            owner = getattr(sim, name, None)
            if hasattr(owner, 'regional_calculation'):
                scope.enter_context(patch.object(owner, 'regional_calculation', resolve))
        yield stats
