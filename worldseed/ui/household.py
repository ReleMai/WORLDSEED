"""Read the existing family ledger only when a resident is visible and introduced."""
from worldseed.ui.npc_activity import in_sight
from worldseed.systems.household_budget import latest_budget
from worldseed.systems.npc_metabolism import work_penalty
from worldseed.systems.workshop_accounts import workshop_summary


def budget_rows(sim,npc):
    h=sim.state.households.get(npc.family_uid)
    if (not h or npc.migration_uid or npc.uid not in h.member_uids or npc.uid not in sim.state.introduced_npcs
            or npc.uid not in sim.state.discovered_npcs or not in_sight(sim,npc)):
        return []
    cash=sum(max(0,n.wealth) for uid in h.member_uids if (n:=sim.state.npcs.get(uid)) and n.alive)
    rows=[("Household cash",f"{cash}c shared, including this resident"),
          ("Household totals",f"{h.total_income}c earned · {h.total_spent}c spent")]
    from worldseed.systems.industry import household_trade
    rows.append(("Family trade", household_trade(sim.state, h)))
    body = npc.metabolism
    if body:
        rows.extend([
            ("Resident", f"Hunger {npc.hunger}/100 · thirst {npc.thirst}/100 · stamina {body['stamina']}/100"),
            ("Stored energy", f"{body['energy']} kcal · {body['digest_calories']} kcal digesting"),
            ("Last meal", f"{body['last_kcal']} kcal" if body["last_meal"] >= 0 else "No meal observed"),
            ("Last active hour", f"{body['last_absorbed']} kcal absorbed · {body['last_burn']} spent"),
            ("Nutrients", f"{body['protein']} g protein · {body['carbs']} g carbs · {body['fat']} g fat"),
            ("Reserves / 100", f"Vitamins {body['vitamins']} · minerals {body['minerals']} · salts {body['electrolytes']}"),
            ("Body mass", f"{(body['lean_g'] + body['fat_g']) / 1000:.1f} kg · {body['fat_g'] / 1000:.1f} kg fat"),
        ])
        penalty = work_penalty(npc)
        if penalty:
            rows.append(("Work strain", f"Physical jobs take {penalty}% longer from nutrition and fatigue"))
    budget = latest_budget(h)
    if budget:
        rows.extend([
            ("At midnight", f"{budget['status'].capitalize()} · {budget['cash']}c before orders"),
            ("Paid work", f"{budget['workers']} of {budget['adults']} adults"),
            ("Food for the day", f"{budget['covered']}/{budget['meal_need']} portions here or coming"),
            ("Shopping estimate", f"{budget['meal_cost']}c for available portions"),
        ])
        if budget['market_gap']:
            missing = budget["market_gap"]
            rows.append(("Out of stock", f"{missing} portion{'s' if missing != 1 else ''} unavailable"))
        if budget['cash_gap']:
            rows.append(("Can't afford", f"Short by {budget['cash_gap']}c"))
        if budget['savings_change'] is not None:
            rows.append(("Last 24 hours", f"{budget['income']}c in · {budget['expenses']}c out · cash {budget['savings_change']:+d}c"))
        if len(h.budgets) > 2:
            days = sum(r['food_gap'] > 0 for r in h.budgets)
            rows.append(("Recent budgets", f"{days} of {len(h.budgets)} days short · cash {budget['cash']-h.budgets[0]['cash']:+d}c"))
    job = npc.employment
    if job:
        owner = sim.state.npcs.get(npc.employer_id)
        known = owner and owner.uid in sim.state.introduced_npcs and owner.uid in sim.state.discovered_npcs
        place = "Town market" if job["role"] == "market" else (owner.name if known else "Local workshop")
        worked = job["hours"] if job["paid_day"] == sim.state.clock_minute // 1440 else 0
        rows.extend([
            ("Employer", f"{place} · {job['rate']}c per completed hour"),
            ("Current job", f"{worked}/4 hours today · {job['paid']}c earned since hire"),
        ])
    book = workshop_summary(npc, sim.state.clock_minute)
    if book:
        rows.extend([
            ("Workshop today", f"{book['status'].capitalize()} · {book['today']}/{book['limit']} batches"),
            ("Last 7 days", f"{book['batches']} batches · {book['sales']}c received"),
            ("Cash costs", f"{book['purchases']}c supplies · {book['fees']}c fees"),
            ("Hired help", f"{book['payroll']}c for {book['help_hours']} hours · {book['assisted']} batches prepared"),
            ("Cash flow", f"{book['cash_profit']:+d}c before household wages"),
            ("Estimated costs", f"{book['materials']}c replacement · {book['labor']}c labor"),
            ("Operating margin", f"{book['operating_margin']:+d}c after estimated costs and fees"),
        ])
        if book['reason']:
            rows.append(("Order constraint", book['reason'].capitalize()))
    if h.logistics_mode=="exact" and h.last_consumed_minute>=0:
        rows.append(("Pantry target",f"{h.reserve_days} fallback rations per active resident"))
        rows.append(("Last day",f"{h.food_shortage} short of food" if h.food_shortage else "No missed daily ration"))
        supplies=[]
        for iid,qty in sorted(h.unmet_needs.items()):
            item=sim.registry.items.get(iid)
            if iid=="food" or item:
                supplies.append(f"{item.name if item else 'Food'} ×{qty}")
        if supplies:
            rows.append(("Last shop short",", ".join(supplies)))
    return rows
