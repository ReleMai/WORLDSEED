"""Bake wall-filtered mono Foley once, outside the render loop."""
from array import array
from math import exp, pi
from pathlib import Path
import sys
import wave


def under_roof(path):
    with wave.open(str(path), "rb") as source:
        assert source.getnchannels() == 1 and source.getsampwidth() == 2
        rate = source.getframerate()
        samples = array("h", source.readframes(source.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    gain = 1 - exp(-2 * pi * 950 / rate)
    # Start loops with their own tail to avoid a seam in the filter.
    low = softer = 0.
    for value in samples[-256:] if path.stem != "thunder" else ():
        low += gain * (value - low)
        softer += gain * (low - softer)
    for i, value in enumerate(samples):
        low += gain * (value - low)
        softer += gain * (low - softer)
        samples[i] = round(softer)
    if sys.byteorder != "little":
        samples.byteswap()
    with wave.open(str(path.with_stem(path.stem + "_inside")), "wb") as out:
        out.setparams((1, 2, rate, len(samples), "NONE", "not compressed"))
        out.writeframes(samples.tobytes())


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "worldseed/assets/sound"
    for name in ("rain", "wind", "thunder"):
        under_roof(root / (name + ".wav"))
