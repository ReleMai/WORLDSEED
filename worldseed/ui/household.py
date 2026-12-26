"""Read the existing family ledger only when a resident is visible and introduced."""
from worldseed.ui.npc_activity import in_sight
from worldseed.systems.household_budget import latest_budget
from worldseed.systems.workshop_accounts import workshop_summary


def budget_rows(sim,npc):
    h=sim.state.households.get(npc.family_uid)
    if (not h or npc.uid not in h.member_uids or npc.uid not in sim.state.introduced_npcs
            or npc.uid not in sim.state.discovered_npcs or not in_sight(sim,npc)):
        return []
    cash=sum(max(0,n.wealth) for uid in h.member_uids if (n:=sim.state.npcs.get(uid)) and n.alive)
    rows=[("Household cash",f"{cash}c shared, including this resident"),
          ("Household totals",f"{h.total_income}c earned · {h.total_spent}c spent")]
    budget = latest_budget(h)
    if budget:
        rows.extend([
            ("At midnight", f"{budget['status'].capitalize()} · {budget['cash']}c before orders"),
            ("Paid work", f"{budget['workers']} of {budget['adults']} adults"),
            ("Food for the day", f"{budget['covered']}/{budget['meal_need']} meals on hand or coming"),
            ("Shopping estimate", f"{budget['meal_cost']}c for available meals"),
        ])
        if budget['market_gap']:
            missing = budget["market_gap"]
            rows.append(("Out of stock", f"{missing} meal{'s' if missing != 1 else ''} unavailable"))
        if budget['cash_gap']:
            rows.append(("Can't afford", f"Short by {budget['cash_gap']}c"))
        if budget['savings_change'] is not None:
            rows.append(("Last 24 hours", f"{budget['income']}c in · {budget['expenses']}c out · cash {budget['savings_change']:+d}c"))
        if len(h.budgets) > 2:
            days = sum(r['food_gap'] > 0 for r in h.budgets)
            rows.append(("Recent budgets", f"{days} of {len(h.budgets)} days short · cash {budget['cash']-h.budgets[0]['cash']:+d}c"))
    book = workshop_summary(npc, sim.state.clock_minute)
    if book:
        rows.extend([
            ("Workshop today", f"{book['status'].capitalize()} · {book['today']}/{book['limit']} batches"),
            ("Last 7 days", f"{book['batches']} batches · {book['sales']}c received"),
            ("Cash costs", f"{book['purchases']}c supplies · {book['fees']}c fees"),
            ("Cash flow", f"{book['cash_profit']:+d}c before household wages"),
            ("Estimated costs", f"{book['materials']}c replacement · {book['labor']}c labor"),
            ("Operating margin", f"{book['operating_margin']:+d}c after estimated costs and fees"),
        ])
        if book['reason']:
            rows.append(("Order constraint", book['reason'].capitalize()))
    if h.logistics_mode=="exact" and h.last_consumed_minute>=0:
        rows.append(("Pantry target",f"{h.reserve_days} fallback rations per active resident"))
        rows.append(("Last day",f"{h.food_shortage} short of food" if h.food_shortage else "Food needs met"))
        supplies=[]
        for iid,qty in sorted(h.unmet_needs.items()):
            item=sim.registry.items.get(iid)
            if iid=="food" or item:
                supplies.append(f"{item.name if item else 'Food'} ×{qty}")
        if supplies:
            rows.append(("Last shop short",", ".join(supplies)))
    return rows
