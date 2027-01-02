"""Interpolate only between admitted consecutive caravan poses."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Travel:
    dx: float
    dy: float
    start: float
    duration: float
    cells: frozenset
    bends: tuple = ()

    def offset(self, now):
        left = max(0., min(1., 1.-(now-self.start)/self.duration))
        if self.bends:
            anchors = ((0.,0.),*self.bends,(self.dx,self.dy))
            distance = (len(anchors)-1)*left
            n = min(int(distance),len(anchors)-2)
            return tuple(a + (b-a)*(distance-n) for a,b in zip(anchors[n],anchors[n+1]))
        return self.dx*left, self.dy*left


def sample(previous, tracks, current, snapshot, now):
    result = {}
    for uid, (foot, look) in current.items():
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
        if z != c:
            continue
        past = getattr(look,'past',())
        bends = ()
        if (x,y) in past:
            # A fast leg can cross several cells during one clock update.
            # Follow the admitted street through its turns, never its chord.
            route = past[:past.index((x,y))]
            cells = frozenset(((x,y,z),(a,b,c),*((u,v,z) for u,v in route)))
            bends = tuple((u+.5-foot.x,v+.5-foot.y) for u,v in route)
        elif abs(x-a)<=1 and abs(y-b)<=1 and (foot.x-old.x)**2+(foot.y-old.y)**2 <= 2.26:
            cells = frozenset(((x,y,z),(a,b,c),(a,y,z),(x,b,z)))
        else:
            continue
        if not cells <= snapshot.current_cells:
            continue
        # Carry fractional travel into the next step without moving the simulation.
        dx,dy = tail.offset(now) if tail else (0.,0.)
        if tail:
            cells |= tail.cells
        dx += old.x-foot.x
        dy += old.y-foot.y
        if len(cells) <= 12:
            duration = getattr(look,'travel_seconds',0.) or (
                min(.45,max(.085, now-step.at)) if step.at >= 0 else .32)
            result[uid] = Travel(dx,dy,now,duration,cells,bends)
    return result
