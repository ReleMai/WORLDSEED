"""Shared, side-effect-free item search and stack ranking."""
from worldseed.systems.gear_slots import fits, storage_key

SORTS = ("Catalog", "Name", "Weight", "Volume", "Count")


def next_sort(current):
    return SORTS[(SORTS.index(current)+1) % len(SORTS)]


def matches(item, query):
    terms = query.casefold().split()
    if not terms:
        return True
    slot = getattr(item, "equip_slot", "")
    fields = [item.name, getattr(item, "category", ""), getattr(item, "material", ""),
              slot, *(fits(item) if slot else ()), *getattr(item, "tags", ()),
              *getattr(item, "utility_roles", ()), *getattr(item, "tool_qualities", ())]
    text = " ".join(filter(None, fields)).casefold().replace("_", " ")
    return all(term in text for term in terms)


def visible_stacks(registry, items, category="all", query="", order="Catalog"):
    rows = [(iid, meta) for iid, meta in items.items()
            if (category == "all" or meta["category"] == category)
            and ((meta.get("project") and query.casefold() in meta["name"].casefold()) or
                 matches(registry.items[meta.get('iid', iid)], query) or
                 (meta.get("book_titles") and query.casefold() in meta["book_titles"].casefold()))]
    if order != "Catalog":
        field = {"Weight": "mass_kg", "Volume": "volume_l", "Count": "count"}.get(order)
        rows.sort(key=lambda r: (-(r[1][field]) if field else 0, r[1]["name"].casefold(), r[0]))
    return rows


def compare_equipped(item, registry, state):
    if item.equip_slot and len(fits(item)) == 2:
        gear = state.player_equipment
        parts = []
        for key in dict.fromkeys(storage_key(gear, side) for side in fits(item)):
            worn = registry.items.get(gear.get(key))
            if worn:
                parts.append(f"{key.replace('_', ' ').capitalize()} · {worn.name} · armor {worn.armor}")
        return " / ".join(parts)
    current = state.player_readied_weapon if item.weapon_damage else state.player_equipment.get(item.equip_slot)
    other = registry.items.get(current)
    if not other:
        return ""
    if current == item.id:
        return "Readied" if item.weapon_damage else "Matching item worn"
    fields = ("weapon_damage", "reach", "accuracy") if item.weapon_damage else ("armor", "insulation")
    changes = [f"{k.replace('weapon_', '')} {getattr(item,k)-getattr(other,k):+d}" for k in fields]
    changes.append(f"{item.mass_g-other.mass_g:+d} g")
    return f"Compared with {other.name} · " + " · ".join(changes)
