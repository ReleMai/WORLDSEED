"""Checkpoint policy for a playable session. The simulation never writes SQLite."""
from worldseed.entities.components import Vitals
from worldseed.systems.progression import summary


class ReloadCheckpoint(Exception):
    """Unwind nested input loops immediately, including timed actions."""


def milestones(sim):
    state = getattr(sim, "state", None)
    return (summary(state).level, len(getattr(state, "visited_settlements", ())),
            getattr(sim, "_sleep_count", 0))


def check_alive(ctx):
    if getattr(ctx.sim, "_reload_on_death", False) and ctx.entities.get(ctx.player_id,Vitals).hp <= 0:
        raise ReloadCheckpoint("Your wounds proved fatal")
