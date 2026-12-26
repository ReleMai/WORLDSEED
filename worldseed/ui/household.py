"""Read the existing family ledger only when a resident is visible and introduced."""
from worldseed.ui.npc_activity import in_sight


def budget_rows(sim,npc):
    h=sim.state.households.get(npc.family_uid)
    if (not h or npc.uid not in h.member_uids or npc.uid not in sim.state.introduced_npcs
            or npc.uid not in sim.state.discovered_npcs or not in_sight(sim,npc)):
        return []
    cash=sum(max(0,n.wealth) for uid in h.member_uids if (n:=sim.state.npcs.get(uid)) and n.alive)
    rows=[("Household cash",f"{cash}c shared, including this resident"),
          ("Household totals",f"{h.total_income}c earned · {h.total_spent}c spent")]
    if h.logistics_mode=="exact" and h.last_consumed_minute>=0:
        rows.append(("Pantry target",f"{h.reserve_days} days of food"))
        rows.append(("Last day",f"{h.food_shortage} short of food" if h.food_shortage else "Food needs met"))
        supplies=[]
        for iid,qty in sorted(h.unmet_needs.items()):
            item=sim.registry.items.get(iid)
            if iid=="food" or item:
                supplies.append(f"{item.name if item else 'Food'} ×{qty}")
        if supplies:
            rows.append(("Last shop short",", ".join(supplies)))
    return rows
