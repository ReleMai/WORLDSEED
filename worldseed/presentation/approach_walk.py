"""Short presentation-only transitions between committed approach steps."""
from contextvars import ContextVar
import time

from worldseed.ui.pointer import WindowCloseRequested


_frame = ContextVar("approach_foot", default=None)


def displayed_foot(sim):
    value = _frame.get()
    return value[1] if value and value[0] is sim else None


class ApproachWalk:
    def __init__(self, term, sim, paint):
        self.term = term
        self.pg = term.pg
        self.sim = sim
        self.paint = paint
        self.clock = self.pg.time.Clock()
        self.duration = .170

    def interrupted(self):
        pg = self.pg
        close = (pg.QUIT, pg.WINDOWCLOSE)
        cancel = False
        for event in pg.event.get([*close, pg.KEYDOWN, pg.MOUSEBUTTONDOWN]):
            if event.type in close:
                raise WindowCloseRequested
            if event.type == pg.KEYDOWN or event.button in (1, 3):
                cancel = True
        return (cancel or getattr(self.term, '_field_cancel', False) is True
                or not getattr(self.term, '_focused', True))

    def __call__(self, start, end):
        # Keep presentation out of player state. Frame latency affects the
        # number of samples, never the number or cost of committed commands.
        from worldseed.presentation.live_gpu_scene import WorldFoot
        started = time.perf_counter()
        while True:
            if self.interrupted():
                return False
            fraction = min(1.0, (time.perf_counter()-started)/self.duration)
            foot = WorldFoot(start[0]+fraction*(end[0]-start[0]),
                             start[1]+fraction*(end[1]-start[1]),self.sim.player_pos.z)
            token = _frame.set((self.sim, foot))
            try:
                self.paint()
            finally:
                _frame.reset(token)
            if fraction >= 1.0:
                return not self.interrupted()
            self.clock.tick(50)
