"""Read-only anvil patterns derived from the player's existing recipe book."""
import json
from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache

from worldseed.config import DATA_DIR
from worldseed.entities.components import Inventory
from . import arrows, crafting_variants as variants, gear_traits, talents, workshop_perks
from .crafting_ingredients import allocate_tag_inputs
from .skill_catalog import SKILLS
from .smith_finish import finish
from .smithing import STOCK as FURNACE_STOCK


METALS = tuple(FURNACE_STOCK.values())
STOCK = frozenset((*variants.HEADS, *FURNACE_STOCK))
SHEET = frozenset(("core:metal_scraps", "core:copper_sheet"))
TABS = {"weapon": ("Weapons", "bladesmithing"), "armor": ("Armor", "armorsmithing"),
        "tool": ("Tools", "toolsmithing")}
# When several recipes share a working edge, name the distinguishing feature.
FORMS = {"core:stone_knife": "Hafted Knife", "core:stone_axe": "Hatchet",
         "core:stone_pick": "Light Pickaxe", "core:crude_hoe": "Bound Hoe",
         "core:crude_lockpick": "Field Lockpick", "core:quarry_sledge": "Quarry Sledge",
         "core:smith_hammer": "Heavy Hammer", "core:armor_hammer": "Armor Hammer"}


@dataclass(frozen=True, slots=True)
class Pattern:
    rid: str
    iid: str
    count: int
    name: str
    tab: str
    skill: str
    icon: str
    units: int
    costs: dict[str, int]
    materials: tuple[str, ...]
    locked: str
    note: str
    fittings: dict[str, str] | None = None


@lru_cache(maxsize=1)
def _icons():
    # Sprite tags are omitted from simulation ItemDefs.
    rows = json.loads((DATA_DIR / "items.json").read_text(encoding="utf-8"))
    return {row["id"]: row["sprite_tag"] for row in rows}


def icon_for(iid):
    return _icons().get(iid,iid.split(":")[-1])


@lru_cache(maxsize=1)
def _core_fittings():
    rows = json.loads((DATA_DIR / "designs.json").read_text(encoding="utf-8"))
    return {d["id"]: {k: v for k, v in d["components"].items() if k != d["primary_component"]}
            for d in rows if d["station"] == "core:forge"}


def valid_fittings(rid, fittings):
    if not isinstance(fittings, dict) or not 1 <= len(fittings) <= 32:
        return False
    if not all(isinstance(k, str) and 0 < len(k) <= 100
               and isinstance(v, str) and ":" in v and len(v) <= 160 for k, v in fittings.items()):
        return False
    if not rid.startswith("core:"):
        return bool(rid)
    options = _core_fittings().get(rid, {})
    return options.keys() == fittings.keys() and all(v in options[k] for k, v in fittings.items())


def is_pattern(recipe):
    """Casting and treating stock are distinct from working a finished form."""
    if len(recipe.outputs) != 1:
        return False
    iid = next(iter(recipe.outputs))
    if iid in STOCK and iid != "core:iron_tool_blank":
        return False
    if iid in arrows.BASES:
        return "core:stone_flake" in recipe.inputs
    return (recipe.station == "core:forge" or "metal_stock" in recipe.input_tags
            or iid.removeprefix("core:") in gear_traits.HEADS
            or iid in variants.EDGE_PARTS or variants.PLATES in recipe.inputs
            or not STOCK.isdisjoint(recipe.inputs) or not SHEET.isdisjoint(recipe.inputs))


def _bill(recipe, iid, inv, registry):
    """Replace the head, keeping paid handles, fittings, liners and bindings."""
    needs = Counter(recipe.inputs)
    tags = dict(recipe.input_tags)
    units = (tags.pop("metal_stock", 0) + 24) // 25
    units += sum(needs.pop(k, 0) for k in STOCK)
    for k in SHEET:
        needs.pop(k, None)
    for k in variants.EDGE_PARTS.get(iid, ()):
        needs.pop(k, None)
    tags.pop("sharp_edge", None)
    if tags:
        order = replace(recipe, inputs=dict(needs), input_tags=tags)
        assigned = allocate_tag_inputs(order, inv, registry)
        totals = Counter()
        for tag, amount in tags.items():
            choices = assigned.get(tag, {})
            totals.update(choices)
            # Show a physical bill even with an empty pack. The exact amounts
            # are re-quoted against the carried inventory on pattern selection.
            missing = amount - sum(choices.values())
            if missing:
                fallback = "core:plant_cordage" if tag == "binding_material" else "core:wood"
                totals[fallback] += missing
        for key, amount in totals.items():
            size = recipe.input_units.get(key, 1)
            needs[key] += (amount + size - 1) // size
    mass = registry.items[iid].mass_g * recipe.outputs[iid]
    mass -= sum(registry.items[k].mass_g * n for k, n in needs.items())
    billet = registry.items["core:steel_billet"].mass_g
    return max(1, units, (mass + billet - 1) // billet), dict(needs)


def _make(sim, known, order, iid, count, name, materials, units, costs, fittings=None):
    item = sim.registry.items[iid]
    parts = "coppersmithing" if materials == ("core:copper",) else "metal_fittings"
    tab, skill = TABS.get(item.category, ("Parts", parts))
    if order.id in sim.registry.recipes and len(materials) > 1:
        # The catalog describes a form. Only the finished piece has a metal.
        base = gear_traits.tier_name(item, "core:iron").removeprefix("Iron ")
        name = FORMS.get(iid, base.removeprefix("Stone "))
    locked = ""
    if order.knowledge and order.knowledge not in sim.state.player_knowledge:
        locked = "Learn " + order.knowledge.split(":")[-1]
    elif order.id in sim.registry.recipes and order.id not in known:
        locked = "Learn this recipe by trial or training"
    rank = talents.effective(sim.state, skill)
    note = f"{SKILLS[skill].title} {rank}"
    if skill in workshop_perks.NAMING:
        tag, title = workshop_perks.NAMING[skill]
        learned = talents.power(sim.state, skill, tag)
        note += f" · {title} {'on' if learned else 'off'} · Rank 5+, Q70+"
    icon = icon_for(iid)
    return Pattern(order.id, iid, count, name, tab, skill, icon, units, costs, materials, locked, note, fittings)


def patterns(sim):
    """Inventory and talent changes affect the bill, never the definition."""
    inv = sim.entities.get(sim.player_id, Inventory)
    registry = sim.registry
    known = (set(sim.state.player_discovered_recipes) if sim.state.player_crafting_discovery_enabled
             else registry.recipes)
    result = {}
    for recipe in registry.recipes.values():
        if not is_pattern(recipe):
            continue
        iid, count = next(iter(recipe.outputs.items()))
        item = registry.items[iid]
        order = workshop_perks.requirements(sim.state, recipe, inv)
        units, costs = _bill(order, iid, inv, registry)
        materials = METALS
        if "core:copper_ingot" in order.inputs or "core:copper_sheet" in order.inputs:
            materials = ("core:copper",)
        elif "core:steel_billet" in order.inputs and not variants.options(order, registry):
            materials = ("core:steel",)
        elif item.category == "material" and item.material == "core:iron":
            materials = ("core:iron",)
        result[order.id] = _make(sim, known, order, iid, count, item.name, materials, units, costs)
    for design in registry.designs.values():
        if design.station != "core:forge":
            continue
        # Use an affordable alternative for each secondary component.
        costs, fittings = Counter(), {}
        for slot, options in design.components.items():
            if slot == design.primary_component:
                continue
            choice = next((k for k, v in options.items() if inv.count(k) - costs[k] >= v["qty"]),
                          next(iter(options)))
            costs[choice] += options[choice]["qty"]
            fittings[slot] = choice
        result[design.id] = _make(sim, known, design, design.output_item, 1, design.name,
                                  METALS, 1, dict(costs), fittings)
    return result
