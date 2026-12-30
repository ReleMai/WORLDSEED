"""Group exact crop weather by the integer inputs of the physical front model."""
from collections import OrderedDict

from worldseed.core.coords import WorldPos
from worldseed.world.generator import WorldGenerator

Q = 65535


def weather_terms(precip, humidity, wind, land, mean, sea):
    """The only rounded climate terms used by the six-slot front and surface rules."""
    return (precip * 100 // Q, humidity * 100 // Q, wind * 100 // Q,
            land * 7 // Q, land * 4 // Q, mean * 65 // Q, sea * 10 // Q)


def front_cells(x, y, dx, dy, fronts):
    return tuple(((x - dx * f * 6 // 24) // 256, (y - dy * f * 6 // 24) // 256) for f in fronts)


class FieldWeather:
    """Cache immutable site data. Reports, roof checks and seasons stay live."""

    def __init__(self, generator):
        self.generator = generator
        self.sites = OrderedDict()
        self.groups = {}
        self.fronts = ()

    def _survey(self, x, y):
        point = x,y
        survey = self.sites.get(point)
        if survey is None:
            c = self.generator.climate_at(WorldPos(x,y))
            terms = weather_terms(c.precipitation_potential, c.humidity, c.wind_strength,
                                  c.continentality, c.mean_temperature, c.maritime_influence)
            survey = (terms, c.prevailing_wind_dx, c.prevailing_wind_dy, c.mean_temperature * 100 // Q)
            self.sites[point] = survey
            if len(self.sites) > 8192:
                self.sites.popitem(last=False)
        else:
            self.sites.move_to_end(point)
        return survey

    def warm(self, plots):
        # Only at preparation, never from movement or inspection.
        if not isinstance(self.generator, WorldGenerator) or self.generator.version not in (8,9):
            return
        for plot in plots:
            if not plot.mature:
                self._survey(plot.x, plot.y)

    def batch(self, env, minute, hours):
        """Each returned rain sequence comes from the ordinary weather service."""
        size = min(hours,24)
        last = max(0,minute) // 720
        first = max(0,minute-(size-1)*60) // 720
        # Include the previous and next band for cloud edges and retained water.
        fronts = tuple(range(max(0, first-1), last+2))
        if self.fronts != fronts:
            self.fronts = fronts
            self.groups.clear()
        samples = {}
        groups = self.groups

        def report(x,y):
            group = groups.get((x,y))
            if group is None:
                terms, dx, dy, warmth = self._survey(x,y)
                key = (terms, front_cells(x,y,dx,dy,fronts))
                if len(groups) >= 8192:
                    groups.clear()
                groups[x,y] = key,warmth
            else:
                key,warmth = group
            found = samples.get(key)
            if found is None:
                weather = env.weather.at(minute,x,y)
                rain = []
                for age in reversed(range(size)):
                    row = env.weather.at(minute - age * 60,x,y) if age else weather
                    rain.append(row["rain"] - row.get("snow",0))
                found = weather["temp_delta"], rain
                samples[key] = found
            return warmth + found[0], found[1]

        return report

    def available(self, env):
        from .environment import WeatherSystem, EnvironmentSystem
        return (isinstance(self.generator, WorldGenerator) and self.generator.version in (8,9)
                and self.generator is getattr(env.weather, "generator", None)
                and getattr(env.weather, "FRONT_SLOTS", None) == 6
                and getattr(env.weather.at,"__func__",None) is WeatherSystem.at
                and getattr(env._crop_temperature,"__func__",None) is EnvironmentSystem._crop_temperature)
