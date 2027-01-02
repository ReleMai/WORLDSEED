"""Local heat and plastic deformation on sixteen contiguous sections of stock."""
from array import array
from worldseed.core import daylight
from .smith_dies import geometry

SECTIONS = 16
WORKABLE = 45
READY = 72
FIRE_MINUTES = 6
SET_MINUTES = 12


def firing_time(fuel_grade):
    # Ordinary unmarked fuel retains the original six-minute heat.
    return 8-min(4,fuel_grade//20)


def heat(job, minute):
    age = max(0, minute-job["last"])
    if job["stage"] == "crucible":
        age += job.get("casting",{}).get("ticks",0)*56//360
    if job["stage"] == "fire":
        duration=job.get("fire_minutes",FIRE_MINUTES)
        return [min(100, h+age*100//duration) for h in job["heat"]]
    if job["stage"] == "mold":
        return [max(0,100-age*100//SET_MINUTES)]*SECTIONS
    return [max(0,h-age*(1 if job["stage"]=="crucible" else 2)) for h in job["heat"]]


def timing(rid, section, fine):
    """Fuller blows at a thick shoulder, shorter strokes at the edge."""
    base=320 if fine else 550
    if section is None:
        return base
    # Use the thickest point under the face. A narrow guard can fall between centers.
    start=256*section//SECTIONS
    thickness=max(b-a for a,b in geometry(rid)[start:start+256//SECTIONS])
    depth=max(-40,min(40,round(thickness)-46))
    return base+depth*(2 if fine else 4)


def strike_reference(h, progress, force, fine, matched, skill):
    if h < WORKABLE:
        return progress, 24+(WORKABLE-h)//2+(0 if fine else 9), 5
    advance = (force*(100 if matched else 64))//100 + skill*2
    damage = (6 if progress >= READY and not fine else 0) + (2 if force < 35 else 0)
    return min(100,progress+advance), damage, 7 if fine else 13


def strike(h, progress, force, fine, matched, skill):
    fn = getattr(daylight.native(),"ws_strike_v1",None)
    if not fn:
        return strike_reference(h,progress,force,fine,matched,skill)
    return tuple(daylight._batch(fn,3,array("i",(h,progress,force,fine,matched,skill))))


def hit(job, minute, section, ms, fine, armor, skill):
    row = heat(job,minute)
    shape = job["shape"]
    force = max(20,100-abs(ms-timing(job["rid"],section,fine))//4)
    amount, damage, loss = strike(row[section],shape[section],force,fine,fine==armor,skill)
    shape[section] = amount
    job["damage"] += damage
    for i in range(max(0,section-1),min(SECTIONS,section+2)):
        row[i] = max(0,row[i]-(loss if i==section else loss//3))
    job["heat"],job["last"] = row,minute
    return damage


def formed(job):
    return bool(job["rid"] and min(job["shape"]) >= READY)
