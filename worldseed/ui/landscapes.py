"""Widescreen paintings shared by the launcher and title. Two fitted frames at most."""
from __future__ import annotations

from math import ceil
from pathlib import Path
import sys

from worldseed.config import PACKAGE_ROOT

PERIOD = 7000
DISSOLVE = 1050


def gallery():
    assets = PACKAGE_ROOT / 'assets'
    if getattr(sys, 'frozen', False):
        shared = Path(sys.executable).parent / '_internal' / 'worldseed' / 'assets'
        if (shared / 'landscapes').is_dir():
            assets = shared
    return tuple(sorted((assets / 'landscapes').glob('*.jpg'))) or (assets / 'title_landscape.jpg',)


class Landscape:
    def __init__(self, pg, start=0):
        self.pg, self.paths = pg, gallery()
        self.start = start
        self.epoch = pg.time.get_ticks()
        self.frames = {}

    def phase(self, now, still=False):
        steps, ms = divmod(0 if still else max(0, now - self.epoch), PERIOD)
        index = (steps + self.start) % len(self.paths)
        t = max(0., (ms - PERIOD + DISSOLVE) / DISSOLVE)
        return index, round(255 * t*t * (3 - 2*t)) if len(self.paths) > 1 else 0

    def _fit(self, index, size):
        key = index, size
        if key in self.frames:
            return self.frames[key]
        pg = self.pg
        try:
            source = pg.image.load(str(self.paths[index]))
        except (OSError, pg.error):
            source = pg.image.load(str(PACKAGE_ROOT / 'assets' / 'title_landscape.jpg'))
        w, h = size
        sw, sh = source.get_size()
        ratio = max(w/sw, h/sh)
        image = pg.transform.smoothscale(source, (ceil(sw*ratio), ceil(sh*ratio)))
        # The paintings keep their subject a little right of center.
        x = round((image.get_width()-w)*.7)
        y = (image.get_height()-h)//2
        frame = image.subsurface((x, y, w, h)).copy()
        if len(self.frames) >= 2:
            del self.frames[next(iter(self.frames))]
        self.frames[key] = frame
        return frame

    def paint(self, target, phase):
        index, alpha = phase
        size = target.get_size()
        frame = self._fit(index, size)
        frame.set_alpha(None)
        target.blit(frame, (0, 0))
        if alpha:
            new = self._fit((index+1) % len(self.paths), size)
            new.set_alpha(alpha)
            target.blit(new, (0, 0))
