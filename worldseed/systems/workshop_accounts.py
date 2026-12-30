"""Short trading books for named operators. Only transactions move money.

The unmatched quantities below cap attribution of receipts after stacks merge.
They are accounting entries, never a source of goods for a recipe or sale.
"""
from __future__ import annotations

from worldseed.systems.household_economy import DAILY_WAGE, debit_purses, record_work_trade
from worldseed.systems.careers import premium, trade_key


DAYS = 7
TOTALS = ("sales", "purchases", "fees", "materials", "labor", "batches")
STAFF = ("payroll", "help_hours", "assisted")
REASONS = {"", "no order", "market supplied", "buyer lacks cash", "low margin",
           "shift full", "inputs unavailable", "fixture fee", "no storage", "low margin or missing inputs"}


def valid_workshop_days(rows):
    if not isinstance(rows, list) or len(rows) > DAYS:
        return False
    last = -1
    for row in rows:
        if not isinstance(row, dict) or row.keys() - set(STAFF) != {*TOTALS, "day", "site", "reason", "unmatched"}:
            return False
        if any(type(row.get(k, 0)) is not int or row.get(k, 0) < 0 for k in STAFF):
            return False
        if not row.get("assisted", 0) <= row.get("help_hours", 0) <= 4:
            return False
        if any(type(row[k]) is not int or row[k] < 0 for k in (*TOTALS, "day")):
            return False
        if row["day"] <= last or not isinstance(row["site"], str) or not row["site"]:
            return False
        if not isinstance(row["reason"], str) or row["reason"] not in REASONS:
            return False
        counts = row["unmatched"]
        if not isinstance(counts, dict) or any(
            not isinstance(i, str) or ":" not in i or type(q) is not int or q < 1
            for i, q in counts.items()
        ):
            return False
        last = row["day"]
    return not rows or last - rows[0]["day"] < DAYS


def _window(npc, day):
    return [r for r in npc.workshop_days
            if day - DAYS < r["day"] <= day and r["site"] == npc.workplace_id]


def open_day(npc, day, reason=""):
    """One entry per day, even after reassignments or a mid-shift reload."""
    rows = _window(npc, day)
    if not rows or rows[-1]["day"] != day:
        rows.append(dict.fromkeys(TOTALS + STAFF, 0))
        rows[-1].update(day=day, site=npc.workplace_id, unmatched={}, reason=reason)
        npc.workshop_days = rows
    for key in STAFF:
        rows[-1].setdefault(key, 0)
    return rows[-1]


def _margin(row):
    return row["sales"] - row["materials"] - row["labor"] - row["fees"] - row.get("payroll", 0)


def _scale(history):
    # Today's first sale cannot immediately justify another expansion.
    # Require sustained trade, and shrink before suspending speculative orders.
    recent = history[-3:]
    if len(recent) == 3 and all(_margin(r) <= 0 for r in recent):
        return "closed", 0
    if recent and _margin(recent[-1]) < 0:
        return "reduced", 1
    if (len(recent) >= 2 and all(_margin(r) > 0 for r in recent[-2:])
            and sum(r["sales"] - r["purchases"] - r["fees"] - r.get("payroll", 0) for r in recent) > 0):
        return "expanded", 4
    return "open", 2


def workshop_summary(npc, minute):
    """Read-only, including when viewed before the next assignment pass."""
    day = minute // 1440
    rows = _window(npc, day)
    if not rows:
        return None
    current = rows[-1] if rows[-1]["day"] == day else {}
    status, limit = _scale(rows[:-1] if current else rows)
    if limit >= 2 and npc.skills.get(trade_key(npc.occupation), 0) >= 9:
        # Masters may bid for one more paid period. A struggling shop still
        # contracts or closes, and each batch requires a fresh fixture booking.
        limit += 1
    if not limit and (current.get("batches") or current.get("purchases")):
        status, limit = "reopening", 1
    reason = current.get("reason", "")
    if reason and reason != "shift full" and limit:
        status = "idle"
    totals = {k: sum(row.get(k, 0) for row in rows) for k in TOTALS + STAFF}
    return dict(totals, status=status, reason=reason, limit=limit, today=current.get("batches", 0),
                cash_profit=totals["sales"] - totals["purchases"] - totals["fees"] - totals["payroll"],
                operating_margin=_margin(totals))


def prepared_shift(npc, minute):
    """One paid hour can shorten one subsequent fixture reservation that day."""
    if not npc.workshop_days:
        return None
    row = npc.workshop_days[-1]
    if (row["site"] == npc.workplace_id and row["day"] == minute // 1440
            and row.get("help_hours", 0) > row.get("assisted", 0)):
        return row


def _labor(npc, minutes, workers):
    # Opportunity cost at the local trade's ordinary hourly wage. The actual
    # town payroll is a separate family receipt and is never paid here.
    wage = DAILY_WAGE.get(npc.occupation, 6) + premium(npc.skills.get(trade_key(npc.occupation), 0))
    return max(1, (wage * minutes * workers + 479) // 480)


def quote_order(commerce, npc, town, proc, inputs, minute, duration, *, owned=False):
    """Return (priority, rejection) without reserving, paying or advancing."""
    book = workshop_summary(npc, minute)
    today = book["today"] if book else 0
    limit = book["limit"] if book else 2
    if today >= max(1, limit):
        return 0, "shift full"
    market = commerce.economy
    # A domestic batch uses supplies already in hand and feeds an empty
    # pantry, even when the market has plenty. Named commercial orders go
    # straight to the workplace and cannot claim this household exception.
    if (owned and not today and limit and not proc.named_only and npc.home_id
            and any(i in commerce.foods for i in proc.outputs)
            and not any(q > 0 and i in commerce.foods for i, q in npc.inventory.items())
            and not any(q > 0 and i in commerce.foods
                        for c in commerce.storage_access.own_storages(npc, town)
                        if c.property_id == npc.home_id for i, q in c.items.items())):
        return 1, ""
    if town.stocks.get(proc.priority_good, 0) >= market.targets.get(proc.priority_good, 30):
        return 0, "market supplied"
    bid = market.barter_value(town.uid, proc.outputs, offered=True)
    if bid > town.wealth:
        return 0, "buyer lacks cash"
    materials = market.barter_value(town.uid, inputs, offered=False)
    labor = _labor(npc, duration, proc.workers)
    fee = int(today > 0)
    spread = bid - materials - fee
    if limit == 0 and spread < 2 * labor:
        return 0, "low margin"
    if spread > 0:
        from .maker_marks import meal_priority
        return max(1, spread - labor) + meal_priority(commerce, town, npc, proc), ""
    # On a first shift, convert already-owned materials or at least cover
    # cash outlay for a basic craft. Commercial cooks and healers need profit.
    if not today and limit > 1 and npc.occupation not in {"cook", "healer"} and (owned or spread == 0):
        return 1, ""
    return 0, "low margin"


def post_batch(commerce, npc, town, proc, inputs, minute, duration):
    """Commit at validated completion only, before consuming the carried batch."""
    row = open_day(npc, minute // 1440)
    if row["batches"]:
        # The first period is covered by the assigned shift. Another period
        # rents the fixture from the town, never from a second business purse.
        if commerce.input_budget(npc, town) < 1 or not debit_purses(commerce._input_payers(npc), 1, npc.uid):
            row["reason"] = "fixture fee"
            return False
        town.wealth += 1
        row["fees"] += 1
        record_work_trade(commerce.state, npc, minute, "fixture_fee", 1, {})
        commerce.economy.record_transaction(town.uid, "npc_workshop_fee", npc.uid, town.uid,
                                            copper_value=1, minute=minute)
    row["materials"] += commerce.economy.barter_value(town.uid, inputs, offered=False)
    row["labor"] += _labor(npc, duration, proc.workers)
    row["batches"] += 1
    row["reason"] = ""
    for iid, qty in proc.outputs.items():
        row["unmatched"][iid] = row["unmatched"].get(iid, 0) + qty
    return True


def post_sale(npc, minute, sold, prices):
    """Recognize only confirmed receipts up to this operator's recent output."""
    day = minute // 1440
    revenue = 0
    for iid, qty in sold.items():
        for row in _window(npc, day):
            lots = row["unmatched"]
            matched = min(lots.get(iid, 0), qty)
            if matched:
                revenue += matched * prices[iid]
                qty -= matched
                lots[iid] -= matched
                if not lots[iid]:
                    del lots[iid]
            if not qty:
                break
    if revenue:
        open_day(npc, day)["sales"] += revenue
