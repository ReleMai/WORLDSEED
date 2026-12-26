"""One-day household forecasts. Only purses, storage and deliveries own assets."""
from __future__ import annotations

from worldseed.core.rng import hash_u64

BUDGET_DAYS = 7
_STATUSES = ("secure", "strained", "market short", "cash short")


def latest_budget(h):
    return h.budgets[-1] if h.budgets else None


def valid_budgets(rows):
    """Older saves have no observations. Each later interval has one opening balance."""
    if not isinstance(rows, list) or len(rows) > BUDGET_DAYS:
        return False
    last = None
    for row in rows:
        if not isinstance(row, dict) or row.get("status") not in _STATUSES:
            return False
        for field in ("minute", "cash", "income_total", "spent_total", "workers", "adults",
                      "meal_need", "meal_cost", "market_gap", "cash_gap", "food_gap", "covered"):
            if type(row.get(field)) is not int or row[field] < 0:
                return False
        if (row["workers"] > row["adults"] or row["market_gap"] > row["food_gap"]
                or row["food_gap"] + row["covered"] > row["meal_need"]
                or row["cash_gap"] != max(0, row["meal_cost"] - row["cash"])):
            return False
        if last and last["minute"] >= row["minute"]:
            return False
        for field, total in (("income", "income_total"), ("expenses", "spent_total"),
                             ("savings_change", "cash")):
            if field not in row or (row[field] is not None and type(row[field]) is not int):
                return False
            if last and row[field] != row[total] - last[total]:
                return False
        last = row
    return True


def food_offers(system, town):
    """Finite, price-ordered offers at the same ask used on arrival."""
    if town is None or system.economy is None:
        return []
    return sorted((system.economy.trade_price(town.uid, iid, buy=True), iid, town.stocks[iid])
                  for iid in system.foods if town.stocks.get(iid, 0) > 0)


def quote_meals(offers, need, cash):
    """Return cost of what exists, missing stock and total uncovered units."""
    left = need
    cost = bought = 0
    for price, _, stock in offers:
        if left <= 0:
            break
        qty = min(left, stock)
        bought += min(qty, max(0, cash - cost) // price)
        cost += price * qty
        left -= qty
    return cost, left, need - bought


def observe_budget(h, minute, cash, workers, adults, need, covered, offers):
    previous = latest_budget(h)
    if previous and previous["minute"] >= minute:
        return previous
    cost, missing, gap = quote_meals(offers, need - covered, cash)
    change = cash - previous["cash"] if previous else None
    # Count only settled flows, even when individual transactions have been pruned.
    income = h.total_income - previous["income_total"] if previous else None
    expenses = h.total_spent - previous["spent_total"] if previous else None
    tomorrow, unavailable, _ = quote_meals(offers, need, cash)
    status = "secure"
    if missing:
        status = "market short"
    elif cost > cash:
        status = "cash short"
    elif unavailable or cash - cost < tomorrow or (change is not None and change < 0 and cash < 3 * tomorrow):
        status = "strained"
    row = dict(minute=minute, cash=cash, income_total=h.total_income, spent_total=h.total_spent,
               income=income, expenses=expenses, savings_change=change, workers=workers, adults=adults,
               meal_need=need, covered=covered, meal_cost=cost, market_gap=missing, food_gap=gap,
               cash_gap=max(0, cost - cash), status=status)
    h.budgets.append(row)
    del h.budgets[:-BUDGET_DAYS]
    return row


def food_choices(system, h, offers, *, comfortable):
    """Prefer variety within a modest premium only when tomorrow is affordable."""
    if not offers:
        return []
    limit = offers[0][0] * (3 if comfortable else 2) // 2

    def preference(offer):
        price, iid, _ = offer
        item = system.registry.items.get(iid) if system.registry else None
        groups = getattr(item, "food_groups", ()) or (system._food_group(iid),)
        repeated = min(h.diet_mix.get(group, 0) for group in groups)
        # Never let a preference beat a cheaper meal above the spending ceiling.
        return (max(price, limit), repeated, -getattr(item, "nutrition", 0), price,
                hash_u64(system.seed, "food-preference", h.uid, iid) % 17, iid)

    return [iid for _, iid, _ in sorted(offers, key=preference)]


def share_meals(requests, portions):
    """Allocate a first helping at each home before buying anyone a second."""
    homes = [(address, urgent) for _, _, address, _, _, urgent in requests if urgent]
    result = dict.fromkeys((address for address, _ in homes), 0)
    while portions and homes:
        next_round = []
        for address, need in homes:
            if not portions:
                break
            result[address] += 1
            portions -= 1
            if need > 1:
                next_round.append((address, need - 1))
        homes = next_round
    return result
