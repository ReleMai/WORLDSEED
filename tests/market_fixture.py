"""Aggregate trade tests share real regional sites without local activation."""
from unittest.mock import patch

from worldseed.sim.engine import Simulation


MARKET_SEED = b"trade-test"


def populate_markets(state, generator, sites=(1, 2)):
    for x in sites:
        town, _, culture, religion, faction = generator.settlement_for_cell(x, 0)
        state.cultures.setdefault(culture.uid, culture)
        state.religions.setdefault(religion.uid, religion)
        state.factions.setdefault(faction.uid, faction)
        state.settlements[town.uid] = town


def generated_markets(make_sim):
    with patch.object(Simulation, "_ensure_nearby_world"):
        fixture = make_sim(MARKET_SEED)
    sim = fixture[-1]
    populate_markets(sim.state, sim.society_gen)
    return fixture
