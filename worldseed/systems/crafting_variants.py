"""Material choices for a learned pattern. The inventory still pays for every part."""
from collections import Counter
from dataclasses import replace

from . import arrows


PRIORITIES = ("auto", "refined", "recovered")
METALS = ("crude_metal", "copper", "iron", "bronze", "steel")
TIERS = ("wood", *METALS)
PREFERENCES = PRIORITIES + TIERS
HEADS = {"core:iron_tool_blank": 16, "core:iron_bloom": 25, "core:steel_billet": 22}
# The plate is structural. Changing the facing still requires the original
# segmented plates, lining and fasteners. Plain plates are already iron.
PLATES = "core:segmented_armor_plates"
STOCK = {
    "wood": ("core:wood",),
    "crude_metal": ("core:metal_scraps",),
    "copper": ("core:copper_ingot",),
    "iron": ("core:iron_bloom", "core:iron_tool_blank"),
    "bronze": ("core:copper_ingot",),
    "steel": ("core:steel_billet",),
}
# Primary pieces on simple patterns, as distinct from bindings and fasteners.
# Javelins keep the whole shaft when fitted with a metal point.
EDGE_PARTS = {
    **{iid: ("core:stone_flake",) for iid in arrows.BASES},
    "core:crude_knife": ("core:stone_flake",),
    "core:stone_knife": (),
    "core:stone_axe": ("core:stone_flake", "core:stone"),
    "core:stone_pick": ("core:stone",),
    "core:stone_hammer": ("core:stone",),
    "core:crude_hoe": ("core:stone",),
    "core:wooden_spear": (),
    "core:bone_awl": ("core:bone",),
    "core:fishing_spear": ("core:stone_flake",),
    "core:leatherworker_awl": ("core:bone_chips",),
    "core:mason_hand_hammer": ("core:stone",),
    "core:quarry_sledge": ("core:stone",),
    "core:basalt_head_mace": ("core:stone",),
    "core:bone_hand_shears": ("core:horn_laminate",),
    "core:splitting_maul": ("core:stone",),
}


def options(recipe, registry):
    """Changing the working part must not replace a handle, binding or catalyst."""
    if len(recipe.outputs) != 1:
        return ()
    iid = next(iter(recipe.outputs))
    if iid in arrows.BASES and EDGE_PARTS[iid][0] in recipe.inputs:
        return METALS
    if iid not in EDGE_PARTS and "metal_stock" not in recipe.input_tags and not (
            "core:iron_bloom" in recipe.inputs or "core:iron_tool_blank" in recipe.inputs
            or PLATES in recipe.inputs
            or iid in ("core:greatsword", "core:steel_tower_shield", "core:steel_helmet")
            and "core:steel_billet" in recipe.inputs):
        return ()
    from .gear_traits import supports_metal
    item = registry.items[iid]
    if not supports_metal(item):
        return ()
    return TIERS if item.id == "core:iron_sword" else METALS


def tiers_in_pack(recipe, registry, inv):
    """Reject absent primary stock before the full batch allocation check."""
    return tuple(tier for tier in options(recipe, registry)
                 if (tier == "iron" and PLATES in recipe.inputs and inv.count(PLATES))
                 or any(inv.count(iid) for iid in STOCK[tier]))


def select(recipe, registry, preference):
    """Apply the choice after talent discounts and quantity scaling, to a copy."""
    if preference in PRIORITIES:
        return recipe
    if preference not in options(recipe, registry):
        raise ValueError("This pattern does not support the selected material.")
    needs = Counter(recipe.inputs)
    tags = dict(recipe.input_tags)
    units = tags.pop("metal_stock", 0)
    product, count = next(iter(recipe.outputs.items()))
    if product in arrows.BASES:
        # One charge supplies all four points in a batch. Only the head changes.
        charges = needs.pop(EDGE_PARTS[product][0])
        needs[STOCK[preference][0]] += charges * (3 if preference == "crude_metal" else 1)
        if preference == "bronze":
            needs["core:metal_scraps"] += 2 * charges
        return replace(recipe, inputs=dict(needs),
                       outputs={arrows.product(product, preference): count})
    if PLATES in needs:
        if preference == "iron":
            return recipe
        units = needs[PLATES] * 6
    if product in EDGE_PARTS:
        for part in EDGE_PARTS[product]:
            needs.pop(part, None)
        tags.pop("sharp_edge", None)
        units = count * 16
    # Each shaped blank replaces one working part. A stock-based pattern uses
    # the same charge as the existing steel sword and pick (one billet each).
    charges = count if product in EDGE_PARTS else (units + 24) // 25
    for iid, per_part in HEADS.items():
        n = needs.pop(iid, 0)
        charges += n
        units += n * per_part
    # Some masonry patterns have particularly heavy heads. Pay at least the
    # remaining mass of the finished piece, even when one blank would suffice
    # for a lighter tool. Do not count the same handle as additional metal.
    shortfall = (registry.items[product].mass_g * count
                 - sum(registry.items[key].mass_g * qty for key, qty in needs.items()))

    def pieces(key, nominal):
        mass = registry.items[key].mass_g
        return max(nominal, (shortfall + mass - 1) // mass)

    if preference == "crude_metal":
        # Unrefined heads spend less stock than refining the full charge.
        needs["core:metal_scraps"] += pieces("core:metal_scraps", (units * 4 + 4) // 5)
    elif preference == "iron":
        if "core:iron_tool_blank" in recipe.inputs or "core:iron_bloom" in recipe.inputs:
            needs.update({key: recipe.inputs[key] for key in HEADS if key in recipe.inputs})
        else:
            needs["core:iron_bloom"] += pieces("core:iron_bloom", charges)
    elif preference == "steel":
        needs["core:steel_billet"] += pieces("core:steel_billet", charges)
    elif preference == "wood":
        needs["core:wood"] += pieces("core:wood", charges)
    else:
        charges = pieces("core:copper_ingot", charges)
        needs["core:copper_ingot"] += charges
        if preference == "bronze":
            # Tin is not a separate commodity. The recovered alloy fraction
            # comes from the same sorted scrap pool as other recycled metals.
            needs["core:metal_scraps"] += 2 * charges
    return replace(recipe, inputs=dict(needs), input_tags=tags)


def working_material(item, ingredients, preference, default):
    """The blade/head, including one inherited from an earlier tool, sets the tier."""
    if preference in TIERS:
        return "core:" + preference
    if item.id == "core:crude_lockpick":
        return "core:crude_metal"
    from .gear_traits import supports_metal
    if supports_metal(item):
        primary = [row for row in ingredients if row["id"] in HEADS or row["id"] == PLATES or row["id"] in
                   ("core:harvest_sickle", "core:socketed_iron_hoe", "core:metal_frame_saw",
                    "core:iron_chisel", "core:metal_scraps", "core:copper_ingot")]
        if primary:
            if item.category == "armor" and all(row["id"] == "core:metal_scraps" for row in primary):
                return "core:crude_metal"
            return max(primary, key=lambda row: (row["mass_g"] * row["qty"], row["id"]))["material"]
    return default
