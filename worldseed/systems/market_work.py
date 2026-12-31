"""Casual sorting work for idle residents when actual trade leaves a backlog."""

LOAD_PER_HOUR = 2
MAX_LOAD = 24
EXCHANGES = {"player_buy", "player_sell", "player_barter", "household_purchase", "town_commission",
             "npc_purchase", "npc_input_purchase", "npc_output_sale", "sea_import"}


def queue_handling(town, transaction):
    if transaction.kind not in EXCHANGES:
        return
    # Aggregate porters absorb any excess beyond a day's casual work. Count
    # goods once on exchange, never a wage, quote, deposit or delivery.
    units = sum(max(0, q) for side in (transaction.offered, transaction.requested)
                for q in side.values())
    town.market_load = min(MAX_LOAD, town.market_load + units)


def plan_shift(households, npc, town, minute):
    if (not households or town.market_load < LOAD_PER_HOUR or town.wealth <= 0
            or npc.age < 16 or npc.work_hours_today >= 4 or npc.work_assignment_day != minute // 1440
            or not households.manages_meals(npc) or minute % 1440 >= 1360):
        return []
    home = households.state.households[npc.family_uid]
    staple = min((households.economy.trade_price(town.uid, iid, True)
                  for iid in households.foods if town.stocks.get(iid, 0) > 0), default=0)
    if (not home.days_short and not home.unmet_needs and
            households.household_wealth(home) >= 2 * len(home.member_uids) * staple):
        return []
    target = households.commerce.market_position(town)
    # No cargo changes hands. A blocked approach can be abandoned safely.
    return [dict(kind="move", x=target.x, y=target.y, z=target.z, physical_path=True),
            dict(kind="perform", action="market_shift")]


def complete_shift(households, npc, town, task, minute):
    """Claim one share of actual demand on completion. Payroll settles at midnight."""
    start = task.get("started_minute")
    if (start is None or task.get("settled") or minute < start + 60 or start // 1440 != minute // 1440
            or town.market_load < LOAD_PER_HOUR or town.wealth <= 0
            or npc.work_assignment_day != minute // 1440 or npc.work_hours_today >= 4
            or not households or not households.manages_meals(npc)):
        return False
    target = households.commerce.market_position(town)
    from worldseed.systems.npc_commerce import at_market
    if not at_market(households.state, getattr(households.commerce, "physicalization", None), npc, town, target):
        return False
    task["settled"] = True
    town.market_load -= LOAD_PER_HOUR
    npc.work_hours_today += 1
    h = households.state.households[npc.family_uid]
    households._ledger(h, minute, "market_shift", member=npc.uid, units=LOAD_PER_HOUR)
    return True
