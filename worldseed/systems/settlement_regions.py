"""Regional traditions chosen at founding, shared by plans and local materials."""
from collections import Counter

from worldseed.config import CHUNK_SIZE, REGION_CHUNKS
from worldseed.core.coords import WorldPos

STYLES = ("dune_court", "pine_march", "reed_coast")
TITLES = ("Salt Courts", "Timber Marches", "Tide Houses")
FAITHS = (("Keepers of the Well", "first-rain feast", "rivers", "hawk"),
          ("Keepers of the Long Fire", "winter lanterns", "hearth", "stag"),
          ("Keepers of the Sound", "river offering", "storms", "raven"))
SEA = frozenset(("core:shore", "core:ocean_wade", "core:ocean_shallow", "core:ocean_shelf",
                 "core:ocean_deep"))


def tradition(terrain, archetype=""):
    if terrain in ("core:sand", "core:desert", "core:dunes"):
        return STYLES[0]
    if terrain in ("core:shore","core:salt_marsh","core:coastal_gravel","core:tidal_flat","core:riverbank") or archetype == "fishing":
        return STYLES[2]
    if terrain in ("core:forest","core:tundra","core:snow","core:taiga") or archetype == "forest":
        return STYLES[1]
    return ""


def survey(world, anchor, archetype=""):
    """Generation only. Use the same versioned base terrain as the town."""
    sample = getattr(getattr(world, "generator", None), "regional_terrain", None)
    if not sample or not anchor:
        return tradition("", archetype)
    point = WorldPos(*anchor, 0)
    terrain = sample(point)
    # Anchors must be safe building land. A sandy market next to the sea can
    # support a coastal town even though its anchor is above the tide line.
    if terrain == "core:sand" and any(sample(point.moved(dx, dy)) in SEA
                                      for dx, dy in ((0, -24), (24, 0), (0, 24), (-24, 0))):
        return "reed_coast"
    return tradition(terrain, archetype)


def district_tradition(world, rx, ry):
    """Use the same bounded land sample for every town sharing a faith."""
    span = CHUNK_SIZE * REGION_CHUNKS
    x0, y0 = rx // 4 * 4, ry // 4 * 4
    # The exact district centre often falls in deep ocean. Sample the centres
    # of its sixteen regions without requesting any plans or preparing terrain.
    votes = Counter(survey(world, (x * span + span // 2, y * span + span // 2))
                    for y in range(y0, y0 + 4) for x in range(x0, x0 + 4))
    votes.pop("", None)
    return votes.most_common(1)[0][0] if votes else ""


def charter(planner, seat):
    if getattr(planner, "version", 0) < 25 or not seat or not seat.settlement_present:
        return ""
    return survey(planner.world, seat.settlement_anchor, seat.settlement_archetype)


def local_stock(town, registry, style, specialties):
    """Change the mix of founding goods without creating extra units."""
    def substitute(source, target, portion):
        n = town.stocks.get(source, 0) // portion
        if n and target in registry.items:
            town.stocks[source] -= n
            town.stocks[target] = town.stocks.get(target, 0) + n

    if style == "dune_court":
        substitute("core:wheat", "core:barley", 3)
        if "mining" in specialties:
            substitute("core:iron_ore", "core:copper_ore", 3)
    elif style == "pine_march":
        if "logging" in specialties:
            substitute("core:wood", "core:pine_bough", 10)
        if "fishing" in specialties:
            substitute("core:turnip", "core:brook_trout", 6)
    elif style == "reed_coast" and "fishing" in specialties:
        substitute("core:turnip", "core:atlantic_cod" if "core:atlantic_cod" in registry.items else "core:smoked_fish", 5)


def facade_variant(shell, plan):
    variant = getattr(plan, "variant_id", "") or ""
    style = getattr(shell, "regional_style", "")
    return style + "|" + variant if style in STYLES else variant


def civic_variant(cell, piece_id, x, y):
    if piece_id == "core:market_stall_piece" and getattr(cell, "market_style", 0):
        return cell.market_style + 3
    if piece_id.startswith("core:town_gate_"):
        return getattr(cell, "gate_span", 0)
    if piece_id == "core:dev43_plowed_soil_piece":
        return (x*5+y*13) % 8
    if piece_id in {"core:market_stall_piece","core:town_rampart","core:town_palisade",
                    "core:cobble_road_piece","core:camp_trash","core:camp_wall_ew"}:
        return (x*7 ^ y*13) % 4
    return 0
