"""Overlapping weather takes, with independent offsets and no mixer loops."""
from math import sin

BEDS = ("rain", "deluge", "wind", "rain_inside", "deluge_inside", "wind_inside")


def levels(weather):
    rain = 0 if weather.get("snow") else max(0., min(1., weather.get("rain",0)/10))
    severity = max(0., min(1., weather.get("storm_intensity",0)/100))
    heavy = max(0., (rain-.25)/.75)
    if rain and weather.get("kind") == "storm":
        heavy = max(heavy, .72*severity)
    wind = min(1., max(0., weather.get("wind_speed",0)/80))
    return {"rain": .40*rain**.5*(1-.55*heavy), "deluge": .54*heavy, "wind": .30*wind}


class WeatherBus:
    """Keep only the current channel and a phase per layer. SDL retires fading tails."""
    def __init__(self):
        self.active = {}
        self.phase = {}

    def update(self, pg, name, source, now, gain):
        current = self.active.get(name)
        if gain < .002:
            if current:
                current[0].fadeout(820)
                self.active.pop(name)
            return
        if current and current[0].get_busy() and now < current[1]:
            # The source itself varies. Ease additional changes in storm strength.
            channel, deadline, previous = current
            gain = previous + .33*(gain-previous)
        else:
            channel = pg.mixer.find_channel()
            if channel is None:
                return
            rate, bits, channels = pg.mixer.get_init()
            stride = channels * (abs(bits)//8)
            # A non-integral stride through each recording also prevents a
            # brief menu or changing rooms from repeating its opening sound.
            phase = (self.phase.get(name, 0.) + .61803398875) % 1
            self.phase[name] = phase
            start = 1.1 + phase * 11
            length = source.get_length() - start - 1.5
            samples = memoryview(source).cast('B')
            take = pg.mixer.Sound(buffer=samples[int(start*rate)*stride:int((start+length)*rate)*stride])
            if current and current[0].get_busy():
                current[0].fadeout(2450)
            channel.set_volume(gain)
            channel.play(take, fade_ms=2100)
            deadline = now + length - 2.7
        depth = .06 * sin(now/6.7) + .03 * sin(now/2.3)
        channel.set_volume(gain*(1-depth), gain*(1+depth))
        self.active[name] = (channel, deadline, gain)
