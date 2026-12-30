"""Shallow furrows link authored beds to freshwater. Only dug cells store water."""
from worldseed.core.coords import WorldPos
from worldseed.entities.components import Inventory
from .state import IrrigationChannel, pos_key
from .water_access import natural_source
from .weather_exposure import precipitation_blocked

# Clockwise from east. These bits also orient the visible branches.
SIDES = ((1, 0), (0, 1), (-1, 0), (0, -1))


def dig(sim, fill=False):
    pos, state = sim.player_pos, sim.state
    key = pos_key(pos.x, pos.y, pos.z)
    inv = sim.entities.get(sim.player_id, Inventory)
    if pos.z or sim.interiors.player_presence() is not None:
        return False, "Dig on open surface soil."
    if not sim.resources.tool_power(inv, "till"):
        return False, "Use a digging stick or hoe."
    if fill:
        if not state.channels.pop(key, None):
            return False, "There is no channel to fill."
        return True, "You backfill the channel. Residual water drains away."
    if key in state.channels:
        return False, "This channel is already open."
    if any(key in table for table in (state.structures, state.roofs, state.containers, state.crops)):
        return False, "Choose an empty strip beside the planted beds."
    piece = sim.settlement_physicalization.cell_at(pos)
    if piece and (piece.structure_piece_id or piece.fixture_piece_id or (
            piece.ground_piece_id and not sim.settlement_physicalization.field_at(pos))):
        return False, "Avoid structures, fixtures and paths."
    tile = sim.world.prepared_tile_at(pos)
    if not tile or "soil" not in tile.terrain.tags or "water" in tile.terrain.tags:
        return False, "Dig on open surface soil."
    feature = sim.resources.prepared_feature_at(pos, sim.clock.minute)
    if feature and feature.stage != "depleted":
        return False, "Clear the vegetation or surface deposit first."

    # Record a physical intake only against real freshwater terrain. Carried
    # water, a puddle, an ocean and a well cannot become perpetual springs.
    intake = 0
    for index, (dx, dy) in enumerate(SIDES):
        neighbor = sim.world.prepared_tile_at(pos.moved(dx, dy))
        if neighbor and natural_source(neighbor) == "fresh":
            intake |= 1 << index
    height = max(0, min(65535, sim.world.generator.sample_fields(pos).elevation))
    state.channels[key] = IrrigationChannel(pos.x, pos.y, height // 8, intake)
    return True, ("A freshwater inlet will feed this channel hourly." if intake else
                  "Channel dug. Link to a freshwater bank or add water by hand.")


def water_channel(sim, channel):
    if channel.water >= 100:
        sim._message("This channel is full.")
        return False
    if (not sim._water_available(sim.player_pos)
            and not sim.entities.get(sim.player_id, Inventory).remove("core:clean_water", 1)):
        sim._message("Fill from nearby freshwater, a well or one carried clean water.")
        return False
    channel.water = min(100, channel.water + 35)
    sim._message(f"Channel filled to {channel.water}%. Water moves each hour.")
    return True


def flow(rows, count):
    """Each directed edge spends only opening water. No instantaneous long runs."""
    water = [row[0] for row in rows]
    for i in range(count):
        budget, elevation, *edges = rows[i]
        head = budget + elevation
        for j in edges:
            if j < 0 or not budget:
                continue
            if j < count:
                delta = head - rows[j][0] - rows[j][1]
                if delta < 2:
                    continue
                transfer = min(100 - water[j], 24, delta // 2)
            else:
                transfer = min(7, max(0, 65 - water[j]))
            paid = min(transfer, budget)
            water[i] -= paid
            water[j] += paid
            budget -= paid
    return water


def _open(state, key):
    return key not in state.structures and key not in state.containers and key not in state.roofs


def _inflow(env, channel):
    if not channel.intake:
        return 0
    prepared = getattr(env.world, "prepared_tile_at", None)
    # A loaded bank may have changed since excavation. For unloaded banks
    # retain the surveyed inlet without activating remote terrain.
    for i, (dx, dy) in enumerate(SIDES):
        if channel.intake & (1 << i):
            bank = prepared(WorldPos(channel.x+dx, channel.y+dy)) if prepared else None
            if bank is None or natural_source(bank) == "fresh":
                return 32
    return 0


def advance(env, minute):
    state = env.state
    channels = [c for key, c in state.channels.items() if _open(state, key)]
    if not channels:
        return
    channels.sort(key=lambda c: (c.y, c.x))
    index = {(c.x, c.y): i for i, c in enumerate(channels)}
    beds, rows = [], []
    for c in channels:
        edges = []
        for dx, dy in SIDES:
            pos = c.x + dx, c.y + dy
            if pos not in index:
                plot = state.crops.get(pos_key(*pos, 0))
                if plot and not plot.mature and plot.health > 0:
                    index[pos] = len(channels) + len(beds)
                    beds.append(plot)
            edges.append(index.get(pos, -1))
        weather = env.weather.at(minute, c.x, c.y)
        rain = 0 if precipitation_blocked(state, (c.x, c.y, 0)) else max(0, weather["rain"] - weather.get("snow", 0))
        source = _inflow(env, c)
        volume = min(100, max(0, c.water + source + rain * 3 - 1))
        rows.append((volume, c.bed, *edges))
    rows.extend((bed.moisture, 0, -1, -1, -1, -1) for bed in beds)
    water = env._channel_flow(rows, len(channels))
    for i, c in enumerate(channels):
        c.water = water[i]
    for i, bed in enumerate(beds, len(channels)):
        bed.moisture = water[i]


def variant(channels, channel):
    sides = channel.intake
    for i, (dx, dy) in enumerate(SIDES):
        if pos_key(channel.x + dx, channel.y + dy, 0) in channels:
            sides |= 1 << i
    return (sides or 5) | (16 if channel.water else 0)
