"""Player pottery remains in the physical kiln from loading through collection."""
from worldseed.core.daylight import kiln_phases
from worldseed.core.rng import hash_u64
from . import pottery, skills

SHELVES = 6
FIRING, COOLING = 75, 45
CYCLE = FIRING + COOLING
LOAD, COLLECT = 2, 1
MAX_KILNS = 128  # Only occupied racks persist. Never evict an unclaimed piece.
STAGES = ("Firing", "Cooling", "Ready", "Cracked")


def valid(raw):
    loads = raw.get("kiln_loads", {})
    if not isinstance(loads, dict) or len(loads) > MAX_KILNS:
        return False
    now = raw.get("clock_minute")
    for uid, rack in loads.items():
        if (not isinstance(uid, str) or not 0 < len(uid) <= 1024 or type(now) is not int
                or not isinstance(rack, list) or len(rack) != SHELVES or not any(rack)):
            return False
        for job in rack:
            if job is None:
                continue
            if (not isinstance(job, dict) or set(job) != {"piece", "start", "risk", "cracked"}
                    or not job["piece"] or not pottery.valid({"unfired_vessel": job["piece"]})
                    or type(job["start"]) is not int or not 0 <= job["start"] <= now
                    or type(job["risk"]) is not int or not 0 <= job["risk"] <= 100):
                return False
            result = job["cracked"]
            if now < job["start"] + CYCLE:
                if result is not None:
                    return False
            elif (type(result) is not bool or result and job["risk"] == 0
                  or not result and job["risk"] == 100):
                return False
    return True


def slots(sim, uid):
    """Detached progress snapshots. Reading a rack never rolls or delivers a piece."""
    rack = sim.state.kiln_loads.get(uid)
    if not rack:
        return (None,) * SHELVES
    now = sim.clock.minute
    running = [(now - job["start"], job["risk"], 0) for job in rack
               if job and job["cracked"] is None]
    phases = iter(kiln_phases(FIRING, CYCLE, running))
    result = []
    for job in rack:
        if job is None:
            result.append(None)
            continue
        piece = job["piece"]
        left = max(0, job["start"] + CYCLE - now)
        phase = next(phases) if job["cracked"] is None else 2 + job["cracked"]
        result.append(dict(id=piece["id"], quality=piece["quality"], profile=piece["profile"][:],
                           risk=job["risk"], remaining=left, progress=(CYCLE-left)/CYCLE,
                           stage=STAGES[phase]))
    return tuple(result)


def load(sim, uid):
    state = sim.state
    if not state.unfired_vessel:
        return "Throw a vessel at a wheel first.", 0
    if uid not in state.kiln_loads and len(state.kiln_loads) >= MAX_KILNS:
        return "Empty one of your other kilns before using a new one.", 0
    rack = state.kiln_loads.setdefault(uid, [None] * SHELVES)
    if None not in rack:
        return "All six slots are occupied. Collect a cooled piece first.", 0
    k = rack.index(None)
    piece = state.unfired_vessel
    risk = pottery.crack_risk(piece["quality"], skills.bonus(sim, "kiln_firing"))
    rack[k] = dict(piece=piece, start=sim.clock.minute, risk=risk, cracked=None)
    state.unfired_vessel = {}
    sim._next_kiln_due = 0
    name = sim.registry.items[piece["id"]].name
    return f"Loaded {name} in slot {k+1}. Return in {CYCLE-LOAD} min after it cools.", LOAD


def complete_due(sim):
    """Jump straight to each deadline. The disposable wake-up hint rebuilds on load."""
    now = sim.clock.minute
    due = getattr(sim, "_next_kiln_due", 0)
    if due is None or now < due:
        return
    next_due = None
    for uid, rack in sim.state.kiln_loads.items():
        finished, rows = [], []
        for k, job in enumerate(rack):
            if not job or job["cracked"] is not None:
                continue
            deadline = job["start"] + CYCLE
            if deadline > now:
                if next_due is None or deadline < next_due:
                    next_due = deadline
                continue
            piece = job["piece"]
            roll = hash_u64(sim.seed, "wheel.firing", uid, k, deadline, piece["id"], piece["quality"]) % 100
            rows.append((CYCLE, job["risk"], roll))
            finished.append(job)
        if rows:
            for job, phase in zip(finished, kiln_phases(FIRING, CYCLE, rows)):
                job["cracked"] = phase == 3
    sim._next_kiln_due = next_due


def collect(sim, uid, slot, inv):
    rack = sim.state.kiln_loads.get(uid)
    if not rack or slot not in ("0", "1", "2", "3", "4", "5") or not rack[int(slot)]:
        return "Choose an occupied kiln slot.", 0
    job = rack[int(slot)]
    if job["cracked"] is None:
        return "Leave this piece in the kiln until it cools.", 0
    piece = job["piece"]
    iid, quality = piece["id"], piece["quality"]
    name = sim.registry.items[iid].name
    from .pack_load import refusal
    output = "core:ceramic_shards" if job["cracked"] else iid
    if reason := refusal(sim, {output:1}):
        return reason, 0
    rack[int(slot)] = None
    if not any(rack):
        del sim.state.kiln_loads[uid]
    if job["cracked"]:
        inv.add("core:ceramic_shards", 1)
        message = f"{name} cracked in the kiln ({job['risk']}% risk). You salvaged the shards."
    else:
        inv.add(iid, 1)
        sim.artifacts.create(iid, "player", sim.clock.minute, quality_hint=quality,
                             components_override={"body": {"material": "core:clay", "quality": quality,
                             "condition": 100}, "crafting": {"quality_version": 1, "recipe_id": iid,
                             "material_quality": quality}})
        message = f"Fired {name} · quality {quality}/100."
    sim.crafting.sync_discoveries(inv)
    skills.practice(sim, "kiln_firing", 4 if job["cracked"] else 9)
    skills.practice(sim, "pottery", 3)
    pottery.on_collection(sim, quality, job["cracked"])
    return message, COLLECT
