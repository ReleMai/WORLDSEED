"""Read-only workstation information for a selected continuous furnishing."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from worldseed.sim.work_duration import player_recipe_minutes
from worldseed.systems import pottery, smith_shop
from worldseed.systems.workshops import STATION_PIECE_ALIASES, WORKSHOP_PROFILES, recipes_for_station


GUIDES = {
    smith_shop.SMELTER: "Balance ore and fuel, then keep the melt in the green band. Use tongs to carry the crucible to the mold.",
    smith_shop.MOLD: "Tip the crucible over the mold. Let the metal set, then collect your ingots and take them to the furnace.",
    smith_shop.FURNACE: "Heat a bar, unfinished piece or damaged gear here. Carry the hot metal to the anvil with tongs.",
    smith_shop.ANVIL: "Bring hot metal from the furnace. Choose a pattern or repair the piece here. Reheat before striking cold metal.",
    smith_shop.TROUGH: "Carry the hot piece here in tongs to cool it between heats or quench it for the final finish.",
    pottery.WHEEL: "Bring clay, choose a pattern and shape the piece. Take the unfired ware to the kiln.",
    pottery.KILN: "Load unfired pieces and return after firing and cooling to collect the finished ware.",
}
GUIDES["core:forge_piece"] = GUIDES[smith_shop.FURNACE]


def play_station(ctx, term, piece, fixture):
    """Use one dispatcher for room objects and their outdoor placements."""
    if piece in (pottery.WHEEL, pottery.KILN):
        from .pottery import play
        return play(ctx, term, fixture, 'throw' if piece == pottery.WHEEL else 'fire')
    from .smithing import play
    return play(ctx, term, fixture)


def workstation_details(sim, furniture) -> str:
    """Describe actual availability and learned recipes, never hidden content."""
    station = STATION_PIECE_ALIASES.get(furniture.piece_id)
    profile = WORKSHOP_PROFILES.get(station)
    guide = GUIDES.get(furniture.piece_id)
    if profile is None and not guide:
        return ""
    status = sim.interiors.furniture_use_status(furniture.uid)
    availability = {
        "available": "Available." if guide else "Available — open the workstation to choose a learned recipe.",
        "busy": "Busy — a worker has reserved this fixture; wait for them to finish.",
        "out_of_reach": "Out of reach — move closer; interior walls block use.",
        "unavailable": "Unavailable in this interior.",
    }[status]
    if guide:
        return availability + "\n" + guide
    lines = [profile.title, profile.purpose, "", availability,
             "Recipes use your carried materials and the original fixture.",
             "Timed process jobs and the separate meal-cooking menu remain outdoor actions.",
             "", "Learned recipes:"]
    inv = sim.entities.get(sim.player_id, Inventory)
    stations = sim.interiors.station_ids_near_player()
    learned = [recipe for recipe in recipes_for_station(sim.registry, station)
               if sim.crafting.recipe_is_discovered(recipe.id)]
    for recipe in learned:
        missing = sim.crafting.missing_requirements(recipe.id, inv, stations)
        skill = getattr(sim, 'player_skill', lambda name: 0)(recipe.skill)
        lines.append(f"{recipe.name} — {player_recipe_minutes(sim,recipe,skill,0)} minutes")
        lines.append("  Needs: " + "; ".join(missing) if missing else "  Ready to craft")
    if not learned:
        lines.append("No learned recipes for this station yet. Learn techniques or experiment with materials.")
    return "\n".join(lines)
