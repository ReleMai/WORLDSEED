"""Observational inventory labels. Only established names may be displayed."""
from worldseed.systems.stolen_goods import claim_name, records


def annotate(state, items, owner):
    lots = records(state, owner)
    if not lots:
        return
    by_item = {}
    for row in lots:
        by_item.setdefault(row["item_id"], []).append(dict(row))
    for key, data in items.items():
        rows = by_item.get(data.get("iid", key))
        if not rows:
            continue
        # A stack may be split into individual volume slots. Apportion its
        # claims once across those slots without editing the actual ledger.
        amount = 0
        details = []
        while rows and amount < data["count"]:
            row = rows[0]
            n = min(row["quantity"], data["count"] - amount)
            details.append(f"Stolen ×{n} · {claim_name(state, row)} · {row['source'].replace('_', ' ')}")
            amount += n
            row["quantity"] -= n
            if not row["quantity"]:
                rows.pop(0)
        data["stolen"] = amount
        data["name"] += " · Stolen" + (f" ×{amount}" if data["count"] > 1 else "")
        data["detail_lines"] = details + data.get("detail_lines", [])
