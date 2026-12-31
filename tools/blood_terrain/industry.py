"""Session-scoped Blood production and household career decisions."""
from array import array
from contextlib import contextmanager, ExitStack
from unittest.mock import patch


def _valid(mode, count, rows, values):
    if mode == 6:
        for i in range(count):
            buy, buzz, bid, stake, relief = values[5*i:5*i+5]
            cash, social, fatigue, walk, prior, price, friends, roll, hour = rows[9*i:9*i+9]
            if (buy not in (0, 1) or buy and (not price or prior >= 105)
                    or buzz != prior + 70*buy or not 0 <= buzz <= 180
                    or not 0 <= bid <= 47 or bid and hour < 17
                    or not 0 <= stake <= 4 or not 0 <= relief <= social
                    or not friends and (stake or relief) or bid + stake + buy*price > cash):
                return False
        return True
    if mode == 0:
        return (min(values) >= 0 and max(values) <= 10000
                and max(values[1::2]) <= 60)
    if mode == 5:
        for i in range(count):
            grade, extra, purity, quality = values[4*i:4*i+4]
            op, source = rows[7*i:7*i+2]
            if (not 0 <= grade <= 100 or extra != (2 if op == 2 else 0)
                    or op == 0 and grade < 1
                    or op == 2 and grade != min(100, source+12)
                    or op in (1, 3, 4) and grade != source
                    or op < 3 and (purity or quality)
                    or op >= 3 and not (1 <= purity <= 100 and 25 <= quality <= 99)):
                return False
        return True
    if mode == 4:
        for i in range(count):
            job, priority, minutes = values[3*i:3*i+3]
            hull, life, steam, walk, coal, iron, rope, timber = rows[8*i:8*i+8]
            if (job not in ((0, 4) if hull else (0, 1, 2, 3))
                    or not 0 <= priority <= 2281 or bool(priority) != bool(job)
                    or minutes != (0, 10, 30, 40, 60)[job]
                    or job & 1 and (not coal or steam > 120)
                    or job & 2 and (not iron or not rope or life > 20)
                    or job == 4 and (not rope or not timber or life > 92)):
                return False
        return True
    if mode == 3:
        for i in range(count):
            duty, wage, grade, reason = values[4*i:4*i+4]
            minute, today, _, base, funds, load, ready, tired, sanitation = rows[9*i:9*i+9]
            if not (0 <= grade <= 2 and wage == base + grade and 0 <= duty <= 4 and 0 <= reason <= 4):
                return False
            if not reason and (funds < wage or not 480 <= minute <= 960 or today >= 6
                    or not (False, load >= 2, ready, tired >= 16, sanitation < 100)[duty]):
                return False
        return True
    if mode == 2:
        return 0 <= values[0] < count
    for i in range(count):
        base, premium, rank, xp = values[4*i:4*i+4]
        _, _, old, prior, hours, wage = rows[6*i:6*i+6]
        if not (0 <= base <= max(1, hours*wage//8) and 0 <= premium <= hours*4//8
                and old <= rank <= 10 and 0 <= xp <= prior + 21):
            return False
        if bool(base) != bool(hours) or rank < 10 and xp >= 70+28*rank:
            return False
    return True


@contextmanager
def industry_batches(sim, client, verify=False):
    stats = dict(batches=0, verified=0, errors=0, fallback=0, dll_ns=0,
                 materials=0, shifts=0, apprentice=0, duties=0, maintenance=0, ore=0, tavern=0)
    industry = getattr(getattr(sim, "economy", None), "industry", None)

    def bind(mode, name):
        original = getattr(industry, name)

        def run(count, rows):
            nonlocal client
            words = (2*count, 4*count, 1, 4*count, 3*count, 4*count, 5*count)[mode]
            if client is None or not 1 <= count <= 40000 or not 1 <= len(rows) <= 240000:
                stats["fallback"] += 1
                return original(count, rows)
            try:
                source = array("i", rows)
            except (OverflowError, TypeError):
                stats["fallback"] += 1
                return original(count, rows)
            try:
                result, ns = client.simulation("ws_industry_v1", array("i", [mode, count]), source, words)
                values = list(result)
                if len(values) != words or not _valid(mode, count, rows, values):
                    raise ValueError(f"invalid industry {name} reply")
            except (EOFError, OSError, RuntimeError, ValueError, TypeError):
                client = None
                stats["errors"] += 1
                stats["fallback"] += 1
                if verify:
                    raise
                return original(count, rows)
            if verify:
                if values != original(count, rows):
                    raise AssertionError(f"Blood industry {name} differs from Python")
                stats["verified"] += 1
            stats["batches"] += 1
            stats["dll_ns"] += ns
            stats[name] += 1
            return values

        return patch.object(industry, name, run)

    with ExitStack() as scope:
        if industry is not None:
            for mode, name in enumerate(("materials", "shifts", "apprentice", "duties", "maintenance", "ore", "tavern")):
                scope.enter_context(bind(mode, name))
        yield stats
