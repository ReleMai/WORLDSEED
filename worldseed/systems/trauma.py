"""Human wound consequences in game units. No rendering or clock ownership."""
from __future__ import annotations

from worldseed.systems.metabolism import healing_percent


REGIONS = ("head", "neck", "chest", "abdomen", "left_arm", "right_arm",
           "left_hand", "right_hand", "left_leg", "right_leg", "left_foot", "right_foot")
ORGANS = {"head": "brain", "neck": "airway", "chest": "lung", "abdomen": "gut"}
OPEN = {"cut", "bite", "pierce", "burn", "slash"}


def healthy_parts():
    return dict.fromkeys(REGIONS, 100)


def armor_group(part):
    if part in ("head", "neck"):
        return "head"
    if part.endswith(("arm", "hand")):
        return "arms"
    if part.endswith(("leg", "foot")):
        return "legs"
    return "torso"


def shock(vitals, wounds):
    internal = max((w.get("organ_damage", 0) for w in wounds), default=0)
    return min(100, 100 - vitals.blood + vitals.pain // 3 + internal // 4)


def blackout(wounds, minute):
    return max(0, max((w.get("blackout_until", 0) for w in wounds), default=0) - minute)


def record(wounds, vitals, minute, wound, *, limit=80):
    part = wound.get("part")
    if wound.get("tissue") == "organ" and part in ORGANS:
        wound.update(organ=ORGANS[part], organ_damage=wound["severity"])
    wounds.append(wound)
    if len(wounds) > limit:
        # Keep the more serious injuries when a patient suffers many small hits.
        least = min(wounds[:-1], key=lambda w: (bool(w.get("scar")), bool(w.get("bleeding")),
                    bool(w.get("fracture")), w.get("severity", 0)))
        wounds.remove(least)
    if (part == "head" and wound["severity"] >= 75) or shock(vitals, wounds) >= 85:
        wound["blackout_until"] = minute + 1 + wound["severity"] // 40


def impairment(wounds, group):
    loss = 0
    for w in wounds:
        if armor_group(w.get("part", "")) != group:
            continue
        acute = w.get("severity", 0) // 4
        if w.get("fracture"):
            acute = max(acute, 25) if not w.get("splinted") else max(6, acute // 2)
        loss += max(acute, w.get("scar", 0))
    return min(60, loss)


def treatments(wound):
    if wound.get("bleeding", 0) > 0 or (wound.get("type") in ("cut", "slash")
            and wound.get("severity", 0) > 0 and not wound.get("bandaged")):
        yield "core:bandage", "Bandage wound"
    if wound.get("fracture") and not wound.get("splinted"):
        yield "core:splint", "Brace fracture"
    if wound.get("infection", 0) or (wound.get("type") in OPEN and wound.get("severity", 0)
                                      and not wound.get("cleaned")):
        yield "core:soap", "Clean wound"


def apply_care(wound, iid, skill, *, state=None):
    """Caller has checked eligibility, reach and actual supply."""
    from .field_traits import ranks
    rank=ranks(state,"medicine")
    bonus = min(6, max(0, skill))
    if iid == "core:bandage":
        bleeding = bool(wound.get("bleeding"))
        wound.update(bleeding=0, bandaged=True)
        if wound.get("infection"):
            wound["infection"]=max(0,wound["infection"]-2*rank("disinfect"))
        if wound.get("organ_damage"):
            wound["organ_damage"]=max(0,wound["organ_damage"]-rank("internal"))
        reduction = 8+rank("wrap")
        result = "You bind the wound and stop the bleeding." if bleeding else "You bandage the wound."
    elif iid == "core:splint":
        wound["splinted"] = True
        reduction, result = 4+rank("splint"), "You brace the fracture with a splint."
    else:
        wound["cleaned"] = True
        wound["infection"] = max(0, wound.get("infection", 0) - 35 - bonus * 4 - 2*rank("clean"))
        if wound.get("type") in ("cut","slash"):
            wound["severity"]=max(0,wound.get("severity",0)-rank("stitch"))
        return "You clean the wound. Check infection again after resting."
    wound["severity"] = max(0, wound.get("severity", 0) - reduction - bonus)
    return result


def heal_hour(state, vitals, wounds, recovery, *, npc=None):
    """One crossed hour. Return whole-body damage attributable to complications."""
    from .field_traits import ranks
    rank=ranks(state if npc is None else None,"medicine")
    rate = healing_percent(state, npc)
    ill = bool(npc.infections if npc else getattr(state, "player_infections", ()))
    kept = []
    harm = 0
    for w in wounds:
        if healed_scar(w):
            kept.append(w)
            continue
        age = w["age_hours"] = w.get("age_hours", 0) + 1
        severity = w.get("severity", 0)
        infection = w.get("infection", 0)
        if w.get("type") in OPEN and severity >= 25+rank("barrier") and not w.get("cleaned"):
            infection = min(100, infection + 1 + int(not w.get("bandaged")) + int(ill) + int(rate < 85))
        elif infection:
            infection = max(0, infection - (4 if w.get("cleaned") else 1))
        if infection or "infection" in w:
            w["infection"] = infection
        if infection >= 60+rank("sepsis"):
            harm += 1
            severity = min(100, severity + 1)
        # Use fixed-point work to preserve partial effort through save/reload.
        gain = (1 + int(bool(w.get("bandaged"))) + int(recovery)) * rate * 3
        bonus=2*rank("rest") if recovery else 0
        if w.get("bandaged"): bonus+=2*rank("fresh")
        if w.get("cleaned"): bonus+=2*rank("soap")
        if w.get("fracture"): bonus+=3*rank("bone")
        gain=gain*(100+bonus)//100
        if infection >= 40:
            gain //= 2
        if w.get("fracture"):
            if not w.get("splinted"):
                gain //= 3
                if age >= 168-4*rank("knit"):
                    w.update(fracture=False, scar=15-rank("scar"))
            elif age >= 72-2*rank("brace"):
                w["fracture"] = False
                gain += 300
        healed, w["mending"] = divmod(w.get("mending", 0) + gain, 300)
        w["severity"] = max(0, severity - healed)
        if w.get("organ_damage"):
            w["organ_damage"] = min(w["organ_damage"], w["severity"])
            if w["organ_damage"] >= 60:
                vitals.blood = max(0, vitals.blood - 1)
                harm += int(age % 6 == 0)
        if w["severity"] or infection or w.get("fracture") or w.get("bleeding") or w.get("scar"):
            kept.append(w)
    wounds[:] = kept
    vitals.pain = max(0, min(100, vitals.pain + harm - (0 if harm else 1 + int(recovery))))
    return harm


def healed_scar(wound):
    return wound.get("scar") and not any(wound.get(k) for k in ("severity", "infection", "bleeding", "fracture"))


def valid_wounds(rows, limit):
    if not isinstance(rows, list) or len(rows) > limit:
        return False
    for wound in rows:
        if not isinstance(wound, dict) or not isinstance(wound.get("part", ""), str):
            return False
        if not isinstance(wound.get("type", ""), str):
            return False
        if wound.get("organ_damage") and wound.get("organ") not in ORGANS.values():
            return False
        for key, maximum in (("severity", 100), ("infection", 100), ("organ_damage", 100),
                             ("scar", 100), ("mending", 299), ("bleeding", None),
                             ("age_hours", None), ("blackout_until", None)):
            value = wound.get(key, 0)
            if type(value) is not int or value < 0 or (maximum is not None and value > maximum):
                return False
    return True
