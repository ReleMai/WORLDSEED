"""Repair an existing piece in the same furnace, tongs and anvil as new work."""
from worldseed.entities.components import Inventory
from . import gear_appearance, gear_slots, meal_quality, moodlets, ore_quality, pack_load
from . import smith_heat as heat
from .gear_traits import is_gear
from .smith_shop import ANVIL, ARMOR_HAMMER, FURNACE, HAMMER, TONGS

WORK = "smith:repair"


def broken(a):
    """Only the player's own breakages qualify, never salvage, sales or NPC losses."""
    if a.owner != "destroyed" or a.condition != 0 or not a.provenance:
        return False
    event = a.provenance[-1]
    return (isinstance(event, dict) and event.get("to") == "destroyed"
            and (event.get("from"), event.get("reason")) in
            (("player", "broken"), (WORK, "repair cancelled")))


def valid(raw, work):
    from .smithing import STOCK
    uid = work["repair"]
    records = raw.get("artifacts")
    if not isinstance(uid, str) or not 0 < len(uid) <= 256 or not isinstance(records, dict):
        return False
    a = records.get(uid)
    return (isinstance(a, dict) and a.get("uid") == uid and a.get("owner") == WORK
            and a.get("base_item") == work["item"] and a.get("quality") == work["quality"]
            and a.get("material") == work["material"] and work["material"] in STOCK.values()
            and type(a.get("condition")) is int and 0 <= a["condition"] < 100
            and work["stage"] in ("fire", "carry", "anvil") and work["count"] == 1
            and not work["rid"] and "fittings" not in work)


def candidates(sim):
    """Use the gear index so opening a furnace never scans NPCs or world history."""
    from .smithing import STOCK
    s = sim.state
    inv = sim.entities.get(sim.player_id, Inventory)
    rows = []
    for item in sim.registry.items.values():
        if not is_gear(item):
            continue
        iid = item.id
        if inv.count(iid):
            rows.extend(a for a in gear_appearance.hand_pieces(s, iid)
                        if 0 < a.condition < 100 and a.material in STOCK.values())
        for uid in s._gear_index.get(("destroyed", iid), ()):
            a = s.artifacts.get(uid)
            if a and broken(a) and a.material in STOCK.values():
                rows.append(a)
    return sorted(rows, key=lambda a: (a.condition, a.name, a.uid))


def _stock(sim, a):
    # A broken weapon may already have yielded scrap. Its record preserves the
    # design and identity, not the missing metal. Charge whole matching bars.
    if a.condition:
        return {}
    from .smithing import STOCK
    iid = next(k for k, m in STOCK.items() if m == a.material)
    mass = sim.registry.items[iid].mass_g
    return {iid: max(1, (sim.registry.items[a.base_item].mass_g + mass - 1) // mass)}


def quote(sim, a):
    return ", ".join(f"{n} × {sim.registry.items[iid].name}" for iid, n in _stock(sim, a).items())


def hammer(sim, work):
    return ARMOR_HAMMER if sim.registry.items[work["item"]].category == "armor" else HAMMER


def _fire(sim, cmd, inv):
    from . import smithing as shop
    if reason := shop.can_grip(sim, inv):
        return reason, 0
    a = next((a for a in candidates(sim) if a.uid == cmd.item), None)
    if not a:
        return "Choose damaged metal gear. Remove worn armor first.", 0
    if a.base_item == TONGS and a.condition and inv.count(TONGS) < 2:
        return "Keep a second pair of tongs to lift this one.", 0
    if any(inv.count(iid) < n for iid, n in _stock(sim, a).items()):
        return f"Bring {quote(sim, a)} to rebuild the broken piece.", 0
    if cmd.payload not in ((), (0,), (1,)):
        return "Choose one furnace fuel.", 0
    fuel = (shop.FUELS[cmd.payload[0]] if cmd.payload else
            next((iid for iid in shop.FUELS if inv.count(iid)), shop.FUELS[0]))
    s, now = sim.state, sim.clock.minute
    duration = heat.firing_time(shop.fuel_grade(s, fuel))
    if not inv.consume({fuel: 1, **({a.base_item: 1} if a.condition else {})}):
        return "Bring coal or charcoal for the furnace.", 0
    meal_quality.move(s, {fuel: 1}, "player")
    if s.player_hand_artifact == a.uid or (gear_slots.in_hand(s) == a.base_item and not inv.count(a.base_item)):
        sim.combat.clear_ready_weapon()
    sim.artifacts.transfer_uid(a.uid, WORK, now, "set in the furnace")
    s.smith_work = shop._blank(dict(item=a.base_item, material=a.material, quality=a.quality,
                                    purity=a.quality, count=1, repair=a.uid, fire_minutes=duration),
                               "fire", cmd.uid, now)
    return f"Heating {a.name}. Lift with tongs in {duration} minutes.", 1


def _return(sim, a, inventory, owner, reason):
    if a.condition:
        inventory.add(a.base_item, 1)
        sim.artifacts.transfer_uid(a.uid, owner, sim.clock.minute, reason)
    else:
        sim.artifacts.transfer_uid(a.uid, "destroyed", sim.clock.minute, "repair cancelled")


def drop_on_death(sim, pile, owner):
    a = sim.state.artifacts[sim.state.smith_work["repair"]]
    _return(sim, a, Inventory(pile.items), owner, "dropped from tongs")


def operate(sim, cmd, piece, inv):
    """Return None only for ordinary smithing or shared heat and tong commands."""
    w = sim.state.smith_work
    if cmd.action == "heat_gear" and piece == FURNACE and not w:
        return _fire(sim, cmd, inv)
    if "repair" not in w or cmd.action in ("heat", "wait", "lift", "place"):
        return None
    if piece != ANVIL or w["stage"] != "anvil" or cmd.action not in ("repair", "bank"):
        return "Heat this piece in the furnace and carry it to the anvil for repair.", 0
    a = sim.state.artifacts[w["repair"]]
    incoming = {a.base_item: 1}
    if cmd.action == "bank":
        if a.condition and (reason := pack_load.refusal(sim, incoming)):
            return reason, 0
        _return(sim, a, inv, "player", "repair cancelled")
        sim.state.smith_work = {}
        return "Set aside without repair.", 1
    tool = hammer(sim, w)
    if cmd.item != tool or not inv.count(tool):
        return f"Use the {sim.registry.items[tool].name.lower()}.", 0
    if min(heat.heat(w, sim.clock.minute)) < heat.WORKABLE:
        return "Too cold. Lift with tongs and reheat at the furnace.", 0
    costs = _stock(sim, a)
    if reason := pack_load.refusal(sim, incoming, costs):
        return reason, 0
    if not inv.consume(costs):
        return f"Need {quote(sim, a)} to rebuild this piece.", 0
    sim.metallurgy.consume_inputs(costs)
    sim.combat.ready_weapon(tool, inv)
    a.condition = 100
    for part in a.components.values():
        if isinstance(part, dict):
            if "condition" in part:
                part["condition"] = 100
            if "wear_remainder" in part:
                part["wear_remainder"] = 0
    _return(sim, a, inv, "player", "repaired at the anvil")
    sim.state.smith_work = {}
    moodlets.impression(sim.state, "mended", sim.clock.minute)
    return f"Repaired {a.name} to full condition.", 3


def wear_tool(sim, inv, outputs):
    """Charge one use after grading a harvest, even when a vein yields two ores."""
    tag = "axe" if ore_quality.WOOD in outputs else "pick" if ore_quality.MINED.intersection(outputs) else ""
    if not tag:
        return
    _, iid = sim.resources.selected_tool(inv, sim.registry, tag)
    a = gear_appearance.piece_for(sim.state, iid, carried=True)
    from .smithing import STOCK
    if a and a.material in STOCK.values():
        sim.combat.wear_player_weapon(inv, sim.registry.items[iid], sim.clock.minute, reason="harvesting")
        if a.condition == 0:
            if not inv.count(iid):
                sim.combat.clear_ready_weapon()
            sim._message(f"{a.name} broke. Rebuild it at a furnace and anvil.")
