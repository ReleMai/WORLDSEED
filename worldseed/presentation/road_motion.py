"""Interpolate only between admitted consecutive caravan poses."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Travel:
    dx: float
    dy: float
    start: float
    duration: float
    cells: frozenset

    def offset(self, now):
        left = max(0., min(1., 1.-(now-self.start)/self.duration))
        return self.dx*left, self.dy*left


def sample(previous, tracks, current, snapshot, now):
    result = {}
    for uid, (foot, _) in current.items():
        if not uid.startswith("actor:caravan:") or uid not in tracks:
            continue
        step = tracks[uid]
        old = step.foot
        tail = previous.get(uid)
        if tail and (now >= tail.start+tail.duration or not tail.cells <= snapshot.current_cells):
            tail = None
        if foot == old:
            if tail:
                result[uid] = tail
            continue
        x,y,z = old.cell
        a,b,c = foot.cell
        if z != c or abs(x-a)>1 or abs(y-b)>1 or (foot.x-old.x)**2+(foot.y-old.y)**2 > 2.26:
            continue
        cells = frozenset(((x,y,z),(a,b,c),(a,y,z),(x,b,z)))
        if not cells <= snapshot.current_cells:
            continue
        # Carry fractional travel into the next step without moving the simulation.
        dx,dy = tail.offset(now) if tail else (0.,0.)
        if tail:
            cells |= tail.cells
        dx += old.x-foot.x
        dy += old.y-foot.y
        if dx*dx+dy*dy <= 3. and len(cells) <= 8:
            duration = min(.45,max(.085, now-step.at)) if step.at >= 0 else .32
            result[uid] = Travel(dx,dy,now,duration,cells)
    return result
