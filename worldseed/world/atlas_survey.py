"""Detached atlas samples taken only on admitted terrain, once per view.

Topography uses the existing 16-cell elevation survey. Weather is sampled
on known ground, at most once per chart block. A pointer never asks the
world for another sample or for a missing plan.
"""
from collections import Counter
from dataclasses import dataclass
from worldseed.world.hydrology import HydrologyGenerator
from worldseed.world.landforms import SEA_LEVEL_REFERENCE


@dataclass(frozen=True)
class AtlasSurvey:
    view: object
    domains: dict
    step: int
    observations: dict
    minute: int
    common_terrain: tuple = ()

    def relief_at(self, x, y):
        if self.view.terrain_at(x, y) is None:
            return None
        domain = self.domains.get(HydrologyGenerator.domain_for_world(x, y))
        if domain is not None:
            return domain.elevation_at(x, y) - SEA_LEVEL_REFERENCE

    def weather_at(self, x, y):
        if self.view.terrain_at(x, y) is None:
            return None
        sample = self.observations.get((x // self.step, y // self.step))
        return sample[2] if sample else None


def read_survey(sim, view):
    hydro = getattr(sim.world.generator, 'hydrology', None)
    weather = getattr(getattr(sim, 'environment', None), 'weather', None)
    minute = int(getattr(getattr(sim, 'clock', None), 'minute', 0))
    player = sim.player_pos
    # A world-aligned stride keeps the same regional observations while
    # panning. At most nine blocks along either dimension intersect a view.
    step = max(8, (max(view.span, view.height) + 7) // 8)
    domains, sites, observations = {}, {}, {}
    terrain = Counter()
    for x, y, tid in view.cells():
        terrain[tid] += 1
        if hydro is not None:
            key = hydro.domain_for_world(x, y)
            if key not in domains:
                domains[key] = hydro.cached_domain(*key)
        if weather is None:
            continue
        block = (x // step, y // step)
        distance = abs(x % step - step // 2) + abs(y % step - step // 2)
        if (x, y) == (player.x, player.y):
            distance = -1
        previous = sites.get(block)
        if previous is None or (distance,x,y) < previous:
            sites[block] = (distance,x,y)
    for key, (_,x,y) in sites.items():
        observations[key] = (x,y,dict(weather.at(minute, x, y)))
    common = tuple(tid for tid,_ in terrain.most_common(4))
    return AtlasSurvey(view, domains, step, observations, minute, common)
