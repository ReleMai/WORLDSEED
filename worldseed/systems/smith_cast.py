"""Casting in a vertical plane. One command advances one tenth of a second."""
from array import array
from math import isqrt, radians, sin, cos
from worldseed.core import daylight
from worldseed.entities.components import Vitals
from . import moodlets, pack_load, smith_heat

# Scene coordinates are in pixels. Mass is in ten-thousandths of a mold.
# A small runner feeds shrinkage, leaving up to 6% tolerance for drips.
FULL = 10000
CHARGE = 10600
LIP_Y = 328
LEFT, RIGHT = 215, 395
COOL = 360


def valid(w):
    c = w.get("casting")
    return (w["stage"] in ("crucible","rest") and isinstance(c,dict)
            and set(c)=={"uid","fill","lost","ticks","rest","stroke"}
            and isinstance(c["uid"],str) and 0<len(c["uid"])<=256
            and all(type(c[k])==int and 0<=c[k]<=upper for k,upper in (
                ("fill",FULL-1),("lost",CHARGE-1),("ticks",COOL),("rest",10),("stroke",4)))
            and c["lost"]+c["fill"]<CHARGE)


def pose(x,angle,tick,stamina):
    # The player grips the tongs on the right, tipping towards the left lip.
    amplitude = max(0,55-stamina)
    x += round(amplitude*(sin(tick*.81)+.42*sin(tick*2.1)))
    y = 195+round(amplitude*.29*cos(tick*1.73))
    a = radians(angle)
    return x,y,round(x-48*cos(a)-40*sin(a)),round(y+48*sin(a)-40*cos(a))


def reference(remaining,angle,drop):
    # Head above the lip falls as the vessel drains. Torricelli outflow,
    # then constant horizontal speed and free fall under 1800 px/s².
    head = max(0,angle-85+remaining*69//CHARGE)
    speed = isqrt(3600*head)
    mass = min(remaining,speed*3//4)
    flight = isqrt(drop*10000//9)
    return mass,speed,flight,speed*flight//1000


def stream(remaining,angle,drop):
    fn = getattr(daylight.native(),"ws_stream_v1",None)
    if fn:
        return tuple(daylight._batch(fn,4,array("i",(remaining,angle,drop))))
    return reference(remaining,angle,drop)


def tick(sim,uid,w,args):
    if len(args)!=2 or not 110<=args[0]<=555 or not 0<=args[1]<=104:
        return "Drag the tongs sideways to aim and down to tip.",0
    if min(smith_heat.heat(w,sim.clock.minute))<smith_heat.WORKABLE:
        return "The crucible has set. Reheat it in the furnace.",0
    x,angle = args
    state,now = sim.state,sim.clock.minute
    body = sim.entities.get(sim.player_id,Vitals)
    c = w.setdefault("casting",dict(uid=uid,fill=0,lost=0,ticks=0,rest=0,stroke=0))
    if c["uid"]!=uid and c["fill"]:
        return "Return to the mold you started.",0
    c["uid"] = uid
    if c["ticks"]>=COOL:
        return "The metal set. Reheat the crucible.",0
    cost = pack_load.stamina_cost(state,7)
    if body.stamina<cost and not c["rest"]:
        c["rest"] = 10
    if c["rest"]:
        c["rest"] -= 1
        if not c["rest"]:
            body.stamina = min(100,body.stamina+15)
        angle = 0
    if angle:
        if c["stroke"]==0:
            body.stamina -= cost
        c["stroke"] = (c["stroke"]+1)%5
    c["ticks"] += 1
    _,_,sx,sy = pose(x,angle,c["ticks"],body.stamina)
    remaining = CHARGE-c["fill"]-c["lost"]
    mass,speed,flight,travel = stream(remaining,angle,LIP_Y-sy)
    # Sweep the jet across the mouth, including partial rim strikes.
    impact = sx-travel
    width = 3+speed//65
    overlap = max(0,min(RIGHT,impact+width)-max(LEFT,impact-width))
    captured = mass*overlap//(2*width)
    c["fill"] += captured
    c["lost"] += mass-captured
    if c["fill"]>=FULL:
        loss = min(20,(c["lost"]+29)//30)
        moodlets.impression(state,"splash" if loss else "clean_cast",now)
        sim.combat.clear_ready_weapon()
        w.pop("casting")
        w.pop("hot_uid",None)
        w.update(stage="mold",uid=uid,last=now,quality=max(1,w["quality"]-loss))
        return f"Mold full · {w['count']} bar(s) · quality loss {loss}. Cool for {smith_heat.SET_MINUTES} min.",1
    if mass==remaining:
        from .smithing import salvage_fracture
        from worldseed.entities.components import Inventory
        state.smith_work = {}
        moodlets.impression(state,"short_cast",now)
        return "Short pour. "+salvage_fracture(sim,sim.entities.get(sim.player_id,Inventory),w),1
    if c["ticks"]==COOL:
        moodlets.impression(state,"set_early",now)
        return "The crucible cooled. Reheat it at the furnace.",0
    return "",0
