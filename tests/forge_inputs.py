"""Closed-loop keyboard driver for the real-time smelter."""
from worldseed.systems import draft, smelting


def stoke(sim, feed, pg):
    base = smelting.preview(sim,feed)
    trace,frames = [],[]
    for _ in range(400):
        heat,steady,scale,lock = draft.reference(base.target,base.fuel_grade,draft.handling(sim),trace)
        if steady>=draft.HOLD:
            break
        vent = heat > base.target+base.window
        pump = not lock and heat<base.target-32
        actions=[]
        if pump:
            actions.append(pg.K_e)
        if vent != bool(trace and trace[-1]&2):
            actions.append(pg.K_q)
        frames.append([pg.event.Event(kind,key=k) for k in actions for kind in (pg.KEYDOWN,pg.KEYUP)])
        trace.append(int(pump)+2*int(vent))
    else:
        raise AssertionError("could not reach a stable melt")
    return frames,(draft.MARK,*feed,*trace)
