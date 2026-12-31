"""Observation only. The field menu never generates terrain or advances crops."""
from worldseed.entities.components import Inventory
from worldseed.systems.cultivation import STAGES, growth_percent, growth_stage, in_season, water_capacity, yield_factor
from worldseed.systems.field_cycle import demand
from worldseed.systems.state import pos_key
from worldseed.systems.water_access import nearby_source


def _current(sim):
    pos = sim.player_pos
    key = pos_key(pos.x, pos.y, pos.z)
    plot = sim.state.crops.get(key)
    crop = sim.registry.crops.get(plot.crop_id) if plot else None
    return crop, plot, sim.state.soils.get(key)


def _field(sim):
    physical = getattr(sim, "settlement_physicalization", None)
    return physical.field_at(sim.player_pos) if physical else None


def _channel(sim):
    pos = sim.player_pos
    return getattr(sim.state, "channels", {}).get(pos_key(pos.x, pos.y, pos.z))


def plot_summary(sim):
    channel = _channel(sim)
    if channel:
        source = "Freshwater intake" if channel.intake else "Rain or connected inlet"
        return f"Irrigation channel · {channel.water}% full · Bed level {channel.bed} · {source}"
    crop, plot, soil = _current(sim)
    if crop:
        stage = ("Ready to harvest" if plot.mature else
                 f"{STAGES[growth_stage(crop, plot)]} · {growth_percent(crop, plot)}% grown")
        return f"{crop.name} · {stage} · Moisture {plot.moisture}% · Health {plot.health}%"
    field = _field(sim)
    if field:
        preferred = sim.registry.crops.get(field.crop_id)
        name = preferred.name if preferred else "Mixed"
        return f"{name} field · Plowed · Ready for seed · {sim.clock.season.title()}"
    terrain = sim.world.prepared_tile_at(sim.player_pos)
    name = terrain.terrain.name if terrain else "Current tile"
    if soil:
        return f"{name} · N/P/K {soil.nitrogen}/{soil.phosphorus}/{soil.potassium} · {sim.clock.season.title()}"
    return f"{name} · {sim.clock.season.title()} · Till open soil before planting"


def farm_rows(sim, *, care=False):
    inv = sim.entities.get(sim.player_id, Inventory)
    crop, plot, _ = _current(sim)
    rows = []
    channel = _channel(sim)
    if not care and not channel:
        if crop:
            status = "ready" if plot.mature else f"{STAGES[growth_stage(crop, plot)]} {growth_percent(crop, plot)}%"
            if plot.mature:
                from worldseed.systems.harvest_rights import notice
                status = notice(sim, plot) or status
            rows.append(("harvest", f"Harvest {crop.name} · {status}"))
        elif _field(sim):
            rows.append(("plant", "Plant a seed · This field is already plowed"))
        else:
            tool = sim.resources.tool_power(inv, "till")
            rows.extend([("till", "Till current tile" if tool else "Till · Needs a digging stick or hoe"),
                         ("plant", "Plant a seed · Review crops and seasons")])
    water = nearby_source(sim, sim.player_pos)
    if water in ("well", "fresh"):
        source = "Use nearby well" if water == "well" else "Use nearby freshwater"
    elif inv.count("core:clean_water"):
        source = f"Uses 1 clean water · {inv.count('core:clean_water')} carried"
    else:
        source = "Needs freshwater, a well or clean water"
    rows.append(("water", f"Irrigate · {source}"))
    if channel:
        rows.append(("backfill", "Backfill channel · Drain and close this segment"))
    else:
        rows.append(("fertilize", f"Fertilize · Uses 1 bone meal · {inv.count('core:bone_meal')} carried"))
        if plot:
            if plot.weeds:
                rows.append(("weed", f"Pull weeds · {plot.weeds}% cover"))
            if plot.vermin:
                rows.append(("trap", f"Clear vermin · {plot.vermin} pests"))
        else:
            rows.append(("dig_channel", "Dig irrigation channel · Needs a hoe or digging stick"))
    rows.append(("inspect", "Inspect plot · Growth, soil and irrigation"))
    return rows


def seed_rows(sim):
    inv = sim.entities.get(sim.player_id, Inventory)
    rows = []
    for crop in sim.registry.crops.values():
        seeds = inv.count(crop.seed_item)
        available = in_season(crop, sim.clock.minute)
        seasons = "/".join(crop.seasons)
        status = f"{crop.growth_hours}h base · {seasons}" if available else f"Plant in {seasons}"
        rows.append(((not (available and seeds), not available, not seeds, crop.name, crop.id),
                     (crop.id, f"{crop.name} · {seeds} seeds · {status} · N/P/K {crop.nitrogen}/{crop.phosphorus}/{crop.potassium}")))
    return [row for _, row in sorted(rows)]


def plot_report(sim):
    crop, plot, soil = _current(sim)
    lines = [plot_summary(sim), ""]
    field = _field(sim)
    if field:
        from worldseed.systems.land_titles import field_note
        lines.append(field_note(sim, sim.player_pos))
        planned = sim.registry.crops.get(field.crop_id)
        crop_name = planned.name if planned else "Mixed crops"
        lines += [f"Village field · {crop_name} · Soil fertility {field.fertility}%",
                  "The farm lane serves these plots. Sow in season, water growing rows or gather ripe produce.", ""]
    if crop:
        stage = growth_stage(crop, plot)
        water, n, p, k = demand(crop, stage)
        lines.append(f"Stage {stage+1} of {len(STAGES)} · {STAGES[stage]} · {crop.disease_family.title()} family")
        lines.append(f"Weeds {plot.weeds}% · Vermin {plot.vermin}. Clear them before they reduce health and yield.")
        if not plot.mature and not in_season(crop, sim.clock.minute):
            lines.append("Growth is paused outside the growing season.")
        if not plot.mature and plot.moisture < 15:
            lines.append("Water urgently. This crop is drying out.")
        elif not plot.mature and plot.moisture > 90:
            lines.append("The soil is waterlogged. Let it dry before irrigating.")
        factor = yield_factor(plot, soil)
        bonus = max(0, sim.player_skill("farming")) // 4
        low = max(1, crop.yield_min * factor // 100) + bonus
        high = max(1, crop.yield_max * factor // 100) + bonus
        if crop.disease_family == "legume":
            lines.append("Healthy legume roots return nitrogen after sprouting in moist, mild conditions.")
        lines += [f"Grows in {' and '.join(crop.seasons)}. Base growth time {crop.growth_hours} hours.",
                  f"This stage uses {water} moisture per hour and {n}/{p}/{k} N/P/K every six hours in season.",
                  f"Disease {plot.disease}%. At current condition expect {low}–{high} produce plus seed at maturity.", ""]
    if soil:
        lines.append(f"Nitrogen {soil.nitrogen} · Phosphorus {soil.phosphorus} · Potassium {soil.potassium}")
        lines.append(f"Organic matter {soil.organic} · Disease pressure {soil.disease_pressure}%")
        lines.append(f"Root water {soil.root_water}/{water_capacity(soil.organic)} · Released below 35% moisture.")
        if soil.subsoil_capacity:
            lines.append(f"Subsoil {soil.subsoil_water}/{soil.subsoil_capacity} · Excess rain refills this deep reserve.")
        if not crop:
            lines.append("Fallow soil converts organic matter into nutrients and loses disease pressure.")
        previous = sim.registry.crops.get(soil.last_crop_id)
        if previous:
            lines.append(f"Last crop was {previous.name}. Rotate outside the {previous.disease_family} family to reduce disease risk.")
        lines.append("One bone meal restores up to 15 nitrogen, 30 phosphorus and 10 potassium.")
    lines += ["", ("Sow one seed during its growing season." if field else
                   "Use a hoe or digging stick to till open soil. Sow one seed during its growing season."),
              "Gather wild onion, carrot or grain and look for seed saving in Crafting. You can also buy seed at a market.",
              "Rain waters crops. Irrigate beside freshwater or a well, or spend one carried clean water.",
              "Excess irrigation flows to adjacent dry crops, then into the roots. Organic matter increases storage.",
              "Health and soil affect growth rate. Harvest a ripe crop to recover produce and replanting seed."]
    lines += ["", "Dig a continuous channel on bare soil from a freshwater bank. Corners connect, diagonals do not.",
              "Water advances one tile per hour toward lower water levels. It seeps into adjacent growing beds up to 65%.",
              "Rain and bank intakes refill channels. Use Irrigate on the channel to add water or Backfill to close it."]
    return "\n".join(lines)
