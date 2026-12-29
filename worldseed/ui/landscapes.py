"""Animated travel plates. Only the two visible paintings stay resident."""
from pathlib import Path
from .road_paintings import RoadPainting

PERIOD = 11000
DISSOLVE = 1050


def gallery():
    return tuple(Path(f"{i:02}.jpg") for i in range(1,31))


class Landscape:
    def __init__(self, pg, start=0):
        self.pg, self.paths = pg, gallery()
        self.start = start
        self.epoch = pg.time.get_ticks()
        self.frames = {}
        self.tick = 0

    def phase(self, now, still=False):
        elapsed = 0 if still else max(0,now-self.epoch)
        self.tick = elapsed//80
        steps, ms = divmod(elapsed, PERIOD)
        index = (steps + self.start) % len(self.paths)
        t = max(0., (ms - PERIOD + DISSOLVE) / DISSOLVE)
        return index, round(255 * t*t * (3 - 2*t))

    def _fit(self,index,size):
        if index not in self.frames:
            if len(self.frames)>=2:
                del self.frames[next(iter(self.frames))]
            self.frames[index]=RoadPainting(self.pg,index)
        source = self.frames[index].frame(self.tick*.08)
        w,h = size
        sw,sh = source.get_size()
        crop = self.pg.Rect(0,0,min(sw,round(sh*w/h)),min(sh,round(sw*h/w)))
        crop.center = (sw//2,sh//2)
        return self.pg.transform.scale(source.subsurface(crop),size)

    def paint(self,target,phase):
        index,alpha = phase
        size = target.get_size()
        target.blit(self._fit(index,size),(0,0))
        if alpha:
            new = self._fit((index+1)%len(self.paths),size)
            new.set_alpha(alpha)
            target.blit(new,(0,0))
