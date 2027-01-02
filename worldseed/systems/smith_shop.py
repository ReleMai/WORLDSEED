"""Shared identities and furnishing costs for the five smithy workstations."""

SMELTER = "core:smelter_piece"
MOLD = "core:ingot_mold_piece"
FURNACE = "core:hooded_forge_piece"
ANVIL = "core:anvil_piece"
TROUGH = "core:quench_trough_piece"

TONGS = "core:smith_tongs"
HAMMER = "core:smith_hammer"
ARMOR_HAMMER = "core:armor_hammer"

# A hooded forge already has a structure recipe. These are indoor fittings.
COSTS = {
    SMELTER: {"core:stone": 10, "core:clay_lump": 5, "core:coal": 2},
    MOLD: {"core:clay_lump": 3, "core:wood": 2},
    ANVIL: {"core:iron_bloom": 4, "core:wood": 2},
    TROUGH: {"core:wood": 5, "core:plant_cordage": 2, "core:clean_water": 4},
}
