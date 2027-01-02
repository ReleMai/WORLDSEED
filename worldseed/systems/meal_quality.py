"""Sparse grade counts beside physical food, ore and fuel. Quantities live in inventory.

Take marked portions first, highest grade first. A mixture of two batches never
turns a single masterwork into a whole sack of masterworks. An unmarked unit
keeps the ordinary effects and price of its item definition.
"""


def label(quality):
    if quality >= 90:
        return "Masterwork"
    if quality >= 70:
        return "Fine"
    if quality < 40:
        return "Rough"
    return "Plain"


def bonus(quality):
    """Extra satisfaction per serving. Calories and stomach volume never change."""
    return 6 if quality >= 90 else 3 if quality >= 70 else -2 if quality < 40 else 0


def player_grade(skill, variety, station=0):
    return min(99, 45 + 4 * max(0, min(10, skill)) + min(9, 3 * max(0, variety - 1))
               + min(6, max(0, station)))


def mark(state, holder, item, count, quality):
    if count <= 0:
        return
    # Standalone harvest simulations can predate the optional grade ledger.
    # Create it on delivery so even the first marked stack keeps its quality.
    if not hasattr(state, "meal_grades"):
        state.meal_grades = {}
    grades = state.meal_grades.setdefault(holder, {}).setdefault(item, {})
    key = str(int(quality))
    grades[key] = grades.get(key, 0) + count


def next_grade(state, holder, item):
    grades = getattr(state, "meal_grades", {}).get(holder, {}).get(item)
    return max(map(int, grades)) if grades else None


def suffix(state, holder, item):
    grade = next_grade(state, holder, item)
    if grade is None:
        return ""
    from .ore_quality import FEED, label as ore_label
    return f" · {ore_label(grade) if item in FEED else label(grade)} q{grade}"


def portions(state, holder, item, amount):
    """Return at most 101 marked runs, regardless of stack size."""
    grades = getattr(state, "meal_grades", {}).get(holder, {}).get(item, {})
    for key in sorted(grades, key=int, reverse=True):
        if amount <= 0:
            break
        qty = min(amount, grades[key])
        yield int(key), qty
        amount -= qty


def lots(state, holder, item, amount, unit):
    """Quote marked runs in withdrawal order, then the unmarked commodity tail."""
    for quality, qty in portions(state, holder, item, amount):
        percent = 150 if quality >= 90 else 120 if quality >= 70 else 80 if quality < 40 else 100
        yield max(1, (unit * percent + 50) // 100), qty
        amount -= qty
    if amount > 0:
        yield unit, amount


def quote(state, holder, item, amount, unit):
    return sum(price*count for price, count in lots(state, holder, item, amount, unit))


def move(state, goods, source, destination=None):
    """After the physical transfer succeeds, move its grades or retire eaten units."""
    ledger = getattr(state, "meal_grades", {})
    if source == destination or source not in ledger:
        return
    stacks = ledger[source]
    for item, amount in goods.items():
        if item not in stacks:
            continue
        grades = stacks[item]
        for quality, qty in portions(state, source, item, amount):
            if destination:
                mark(state, destination, item, qty, quality)
            key = str(quality)
            grades[key] -= qty
            if not grades[key]:
                del grades[key]
        if not grades:
            del stacks[item]
    if not stacks:
        del ledger[source]


def carried_materials(state, inv):
    """Capture only marked fuels and scraps, never the entire pack or ledger."""
    from .ore_quality import MATERIALS
    stacks = state.meal_grades["player"]
    return {iid: (inv.count(iid), sum(stacks[iid].values()))
            for iid in MATERIALS if iid in stacks}


def retire_spent_materials(state, inv, before):
    """Cover plain pack debits such as construction and firewood.

    Trade, storage, crafts and nested commands move their own grades. Deduct
    those marked units from the physical spend so nothing is retired twice.
    """
    stacks = state.meal_grades.get("player", {})
    for iid, (old_count, old_marked) in before.items():
        if iid not in stacks:
            continue
        spent = old_count - inv.count(iid)
        moved = old_marked - sum(stacks[iid].values())
        if spent > 0 and spent > moved:
            move(state, {iid: spent - max(0, moved)}, "player")


def _inventory_index(raw, ledger, player_inventory):
    """Resolve only marked holders. This runs during verification, never on a frame."""
    stocks = {} if player_inventory is None else {"player": player_inventory}
    def table(name):
        rows = raw.get(name, {})
        return rows if isinstance(rows, dict) else {}

    for holder in ledger:
        if not isinstance(holder, str):
            continue
        for name, column in (("settlements", "stocks"), ("npcs", "inventory"), ("caravans", "goods"), ("merchant_ships", "goods"), ("cargo", "items")):
            row = table(name).get(holder)
            if isinstance(row, dict):
                stocks[holder] = row.get(column, {})
        for name in ("household_deliveries", "workplace_shipments", "freight_orders"):
            lot = table(name).get(holder)
            if isinstance(lot, dict) and isinstance(lot.get("item_id"), str):
                stocks[holder] = {lot["item_id"]:lot.get("quantity", 0)}
        for prefix, name, column in (("ground:", "ground_piles", "items"), ("work:", "player_unfinished_crafts", "inputs")):
            if holder.startswith(prefix):
                row = table(name).get(holder[len(prefix):], {})
                stocks[holder] = row.get(column, {}) if isinstance(row, dict) else {}
        if holder.startswith("container:") or ":pile:" in holder:
            stocks[holder] = {}
    if any(str(k).startswith("container:") for k in ledger):
        for row in table("containers").values():
            if isinstance(row, dict) and (key := "container:" + str(row.get("uid"))) in ledger:
                stocks[key] = row.get("items", {})
    if any(":pile:" in str(k) for k in ledger):
        for uid, plan in table("interiors").items():
            if not isinstance(plan, dict) or not isinstance(plan.get("piles"), list):
                continue
            for pile in plan["piles"]:
                if isinstance(pile, dict) and (key := f"{uid}:pile:{pile.get('uid')}") in ledger:
                    stocks[key] = pile.get("items", {})
    return stocks


def validate(raw, player_inventory=None):
    ledger = raw.get("meal_grades", {})
    if not isinstance(ledger, dict):
        return ["invalid meal grade ledger"]
    if not ledger:
        return []
    from .ore_quality import FEED, GRADED
    stocks = _inventory_index(raw, ledger, player_inventory)
    for holder, items in ledger.items():
        if not isinstance(holder, str) or not holder or not isinstance(items, dict) or not items:
            return ["invalid meal grade holder"]
        for item, grades in items.items():
            if (not isinstance(item, str) or ":" not in item or not isinstance(grades, dict)
                    or not 1 <= len(grades) <= 101):
                return ["invalid meal grade stack"]
            kind = "ore" if item in FEED else "material" if item in GRADED else "meal"
            for key, qty in grades.items():
                if (not isinstance(key, str) or len(key) > 3 or not key.isdecimal()
                        or not 0 <= int(key) <= 100 or key != str(int(key))
                        or type(qty) is not int or qty <= 0):
                    return [f"invalid {kind} grade or quantity"]
            if item in GRADED and holder != "player" and holder not in stocks:
                return [f"unknown {kind} grade holder: {holder}"]
            if holder in stocks:
                stock = stocks[holder]
                quantity = stock.get(item, 0) if isinstance(stock, dict) else 0
                if type(quantity) is not int or sum(grades.values()) > quantity:
                    return [f"{kind} grade count exceeds inventory: {holder} {item}"]
    return []
