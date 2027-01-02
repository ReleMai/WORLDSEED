"""Replay the pump and vent controls at ten samples per second."""
from array import array
from dataclasses import replace
from worldseed.core import daylight
from worldseed.entities.components import Vitals
from . import skills, pack_load

MARK = -121
HOLD = 60
COOLDOWN = 6
MAX_TICKS = 1200


def handling(sim):
    return min(36, skills.bonus(sim,"smithing") + skills.bonus(sim,"crafting")
               + skills.score(sim,"dexterity") + skills.bonus(sim,"smelting")//2)


def reference(target, grade, control, samples):
    """A stroke burns over four ticks. Hot trapped gases require an open damper."""
    heat, held, scale, lock = 350, 0, 0, 0
    width = 54 + control
    for i, button in enumerate(samples):
        if button & 1:
            if lock:
                raise ValueError("Pumping too quickly")
            lock = COOLDOWN
        puff = 31 + grade//20 - control//8 if lock >= 3 else 0
        lock = max(0,lock-1)
        if button & 2:
            draw = -24
        elif heat > target+width:
            draw = 2
        else:
            draw = 8 if heat < target-140 else -7
        drift = (i//9%5-2) * (4-control//10)
        heat = max(250,min(target+210,heat+draw+puff+(0 if heat>target+width else drift)))
        if abs(heat-target)<=width:
            held += 1
        elif heat > target+width:
            scale += 1
    return heat, held, scale, lock


def replay(target,grade,control,samples):
    fn = getattr(daylight.native(),"ws_draft_v1",None)
    if not fn:
        return reference(target,grade,control,samples)
    return tuple(daylight._batch(fn,4,array("i",(target,grade,control,*samples))))


def assess(sim,base,samples):
    if base.reason:
        return base
    control = handling(sim)
    heat,held,scale,lock = replay(base.target,base.fuel_grade,control,samples)
    loss = min(55,(scale+2)//3)
    purity = max(1,min(100,base.purity+min(10,held//6)-loss))
    quality = max(1,min(100,base.quality+min(24,held*2//5)-loss))
    return replace(base,heat=heat,steady=held,purity=purity,quality=quality,
                   window=54+control,scale_loss=loss,cooldown=lock)


class Effort:
    """Bill muscular work immediately, even if the player later cancels."""
    def __init__(self,sim):
        self.sim = sim
        self.body = sim.entities.try_get(sim.player_id,Vitals)
        self.rest = 0
        self.recovering = False
        self.debt = 0

    @property
    def stamina(self):
        return self.body.stamina if self.body else 100

    def spend(self,points):
        cost = pack_load.stamina_cost(self.sim.state,points)
        if self.recovering or self.stamina<cost:
            self.recovering = True
            return False
        if self.body:
            self.body.stamina -= cost
        self.rest = 0
        self.debt += cost
        return True

    def breathe(self,ms):
        if self.debt or self.recovering:
            self.rest += ms
            if self.rest>=1000:
                self.rest %= 1000
                if self.body:
                    amount = min(10,self.debt) if not self.recovering else 12
                    self.body.stamina = min(100,self.body.stamina+amount)
                    self.debt = max(0,self.debt-amount)
                self.recovering = False
