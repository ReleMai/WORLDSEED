"""Ore shares the existing sparse holder/item grade ledger with prepared meals.

The 'meal_grades' save key predates ore assays. Keeping a single ledger preserves
the withdrawal order in storage, shipments, trade, ground piles and unfinished work.
"""
from worldseed.core.rng import hash_u64

from . import industry, meal_quality

RAW = frozenset(("core:copper_ore", "core:iron_ore", "core:tin_ore"))
REFINED = frozenset(("core:washed_ore_fragments", "core:copper_granules"))
FEED = RAW | REFINED


def label(grade):
    return "Bonanza" if grade >= 90 else "Rich" if grade >= 70 else "Lean" if grade < 40 else "Standard"


def assay(native, seed, face, item, skill, water, pick=0):
    """Nearby faces share a mineral signal. A sharper pick separates more gangue."""
    rich = hash_u64(seed, "ore-lode", item, face.x//4, face.y//4, face.z) % 101
    speck = hash_u64(seed, "ore-face", item, face.x, face.y, face.z) % 101
    node = (3*rich + speck)//4
    selection = min(100,node+3*max(0,min(9,pick)))
    row = [0, selection, min(12, max(0, -face.z)),
           min(10, max(0, int(skill))), min(255, max(0, water)), 0, 0]
    return getattr(native, "ore", industry.ore)(1, row)[0]


def mined_grade(sim, inv, face, item):
    from . import mine_water
    return assay(sim.economy.industry, sim.seed, face, item, sim.player_skill("mining"),
                 mine_water.depth_at(sim.state, sim.player_pos), sim.resources.tool_power(inv,"pick"))


def associated_tin(seed, face, outputs):
    """One small parcel of accessory cassiterite in selected copper-bearing lodes."""
    if outputs.get("core:copper_ore") and hash_u64(seed,"cassiterite",face.x//3,face.y//3,face.z)%3 == 0:
        outputs["core:tin_ore"] = 1


def runs(state, holder, item, quantity):
    """Withdraw marked ore first, then ordinary stock from legacy and bulk sources."""
    for grade, count in meal_quality.portions(state, holder, item, quantity):
        yield grade, count
        quantity -= count
    if quantity:
        yield 50, quantity


def feed_grade(state, holder, costs):
    """Weight only the ore actually spent. A legacy charge takes its ordinary path."""
    marked = getattr(state, "meal_grades", {}).get(holder)
    if not marked or not any(iid in marked and iid in FEED for iid in costs):
        return None
    total = amount = 0
    for iid, quantity in costs.items():
        if iid in FEED:
            for grade, count in runs(state, holder, iid, quantity):
                total += grade*count
                amount += count
    return total//amount if amount else None


def open_boulder(sim, inv, load, op):
    """Recover one physical rock. The crusher's two extra pieces accrue once per rock."""
    if len(load.items) != 1:
        return 0, "A boulder must contain a single mineral."
    item, quantity = next(iter(load.items.items()))
    if item not in RAW or quantity <= 0:
        return 0, "There is no suitable ore in this rock."
    state = sim.state
    lots = list(runs(state, load.uid, item, quantity))
    rows = []
    for grade, _ in lots:
        rows.extend((2 if op == "crush" else 1, grade, 0, 0, 0, 0, 0))
    native = getattr(getattr(sim, "economy", None), "industry", None)
    result = getattr(native, "ore", industry.ore)(len(lots), rows)
    extra = result[1]
    total = 0
    for index, (_, count) in enumerate(lots):
        grade = result[index*4]
        total += grade*count
        meal_quality.mark(state, "player", item, count, grade)
    average = total//quantity
    if extra:
        meal_quality.mark(state, "player", item, extra, average)
    meal_quality.move(state, load.items, load.uid)
    inv.add(item, quantity + extra)
    del state.cargo[load.uid]
    return quantity + extra, f"{label(average)} {sim.registry.items[item].name} · q{average}"


def details(state, holder, item, count):
    """A compact description of each physical grade, highest withdrawn first."""
    if item not in FEED or count < 1:
        return []
    rows = ["Ore purity · Best marked pieces used first"]
    left = count
    for grade, amount in meal_quality.portions(state, holder, item, count):
        rows.append(f"{label(grade)} · q{grade}/100 · {grade}% purity × {amount}")
        left -= amount
    if left:
        rows.append(f"Unassayed · q50/100 × {left}")
    rows.append("Richer ore raises metal purity and quality at the smelter.")
    if item=="core:copper_ore":
        rows.append("Some copper veins also yield tin ore for bronze.")
    return rows


def workshop_output(system, holder, item, count, grade, minute):
    """Follow a graded charge to the physical location that received the output."""
    if grade is None or count < 1:
        return
    if item in REFINED:
        meal_quality.mark(system.state, holder, item, count, grade)
    elif item in ("core:iron_bloom", "core:copper_ingot"):
        from .metallurgy import MetallurgySystem
        economy = getattr(system, "economy", None) or getattr(getattr(system, "commerce", None), "economy", None)
        metals = MetallurgySystem(system.state, system.registry, system.seed)
        metals.industry = getattr(economy or system, "industry", None)
        for _ in range(count):
            metals.smelt(item, holder, minute, 0, grade)


def aggregate_charge(state, holder, costs, batches):
    """Pool only charges containing assayed pieces. The generic tail stays generic."""
    if not batches or holder not in state.meal_grades:
        return None, 0
    for item, quantity in costs.items():
        if item not in FEED or not quantity:
            continue
        marked = sum(n for _, n in meal_quality.portions(state, holder, item, quantity))
        if marked:
            per_charge = max(1, quantity//batches)
            used = min(batches, (marked+per_charge-1)//per_charge)
            return feed_grade(state, holder, {item:min(quantity, used*per_charge)}), used
    return None, 0


def consume_metal(state, owner, costs):
    """Retire real batches in metallurgy order without synthesizing legacy units."""
    if not state.metal_batches:
        return
    from .metallurgy import MetallurgySystem
    for item, amount in costs.items():
        if item not in MetallurgySystem.METAL_ITEMS or amount <= 0:
            continue
        matching = (b for b in state.metal_batches.values() if b.owner == owner and b.item_id == item)
        for batch in sorted(matching, key=lambda b: (b.quality, b.uid))[:amount]:
            del state.metal_batches[batch.uid]
