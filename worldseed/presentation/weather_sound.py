"""Finite overlapping field recordings. Mixer time never changes the game clock."""
from dataclasses import dataclass
from math import exp, sin

BEDS = ("rain", "deluge", "wind", "rain_inside", "deluge_inside", "wind_inside", "stream")


def levels(weather):
    rain = 0 if weather.get("snow") else max(0., min(1., weather.get("rain", 0) / 10))
    severity = max(0., min(1., weather.get("storm_intensity", 0) / 100))
    heavy = max(0., (rain - .25) / .75)
    if rain and weather.get("kind") == "storm":
        heavy = max(heavy, .72 * severity)
    wind = min(1., max(0., weather.get("wind_speed", 0) / 80))
    return {"rain": .40 * rain**.5 * (1 - .55 * heavy), "deluge": .54 * heavy, "wind": .30 * wind}


@dataclass
class Layer:
    channel: object
    take: object
    deadline: float
    last: float
    gain: float
    pan: float
    target: float
    direction: float

    def owns_channel(self):
        # The mixer can recycle a channel during a lengthy modal pause.
        return self.channel.get_sound() is self.take

    def mix(self, now):
        dt = max(0., now - self.last)
        self.last = now
        self.gain += (self.target - self.gain) * (1 - exp(-dt / 1.45))
        self.pan += (self.direction - self.pan) * (1 - exp(-dt / .8))
        self.channel.set_volume(self.gain * min(1., 1. - self.pan), self.gain * min(1., 1. + self.pan))


class WeatherBus:
    """One current take per layer. SDL handles fading tails, including room transitions."""
    def __init__(self):
        self.active = {}
        self.phase = {}

    def quiet(self):
        for layer in self.active.values():
            if layer.owns_channel():
                layer.channel.fadeout(1700)
        self.active.clear()

    def tick(self, now):
        # Smooth position and gain between less frequent environment samples.
        for layer in self.active.values():
            if layer.owns_channel():
                layer.mix(now)

    def update(self, pg, name, source, now, gain, pan=0.):
        current = self.active.get(name)
        if current and not current.owns_channel():
            self.active.pop(name)
            current = None
        if gain < .002:
            if current:
                current.channel.fadeout(2300)
                self.active.pop(name)
            return

        i = BEDS.index(name)
        if name != "stream":
            pan = .08 * sin(now / (5.8 + i) + i) + .035 * sin(now / 2.3)
        if current and now < current.deadline:
            current.target, current.direction = gain, pan
            return

        channel = pg.mixer.find_channel()
        if channel is None:
            return
        rate, bits, channels = pg.mixer.get_init()
        stride = channels * (abs(bits) // 8)
        # Two unrelated phase advances vary start, length and overlap. Different
        # sources cannot lock together, even if a storm starts them at once.
        phase, width = self.phase.get(name, ((now * .013 + i * .37) % 1, (now * .047 + i * .61) % 1))
        phase = (phase + .61803398875) % 1
        width = (width + .41421356237) % 1
        self.phase[name] = phase, width
        available = source.get_length() - 1.8
        length = min(available, 19.5 + 10.5 * width)
        start = .9 + phase * (available - length)
        samples = memoryview(source).cast("B")
        take = pg.mixer.Sound(buffer=samples[int(start * rate) * stride:int((start + length) * rate) * stride])
        overlap = 2.9 + 1.5 * phase
        if current:
            current.channel.fadeout(int(1000 * overlap))
        channel.play(take, fade_ms=int(850 * overlap))
        layer = Layer(channel, take, now + length - 5., now,
                      current.gain if current else gain, current.pan if current else pan, gain, pan)
        self.active[name] = layer
        layer.mix(now)
