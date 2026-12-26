"""Read-only clinical detail for the existing pageable equipment route."""
from worldseed.systems import trauma


def overview(state, vitals):
    wounds = state.player_wounds
    remaining = trauma.blackout(wounds, state.clock_minute)
    if remaining:
        yield f"Unconscious · wait {remaining} min"
    if not wounds:
        return
    yield f"Shock {trauma.shock(vitals, wounds)}/100 · bleeding {sum(w.get('bleeding', 0) for w in wounds)}"
    yield (f"Grip loss {trauma.impairment(wounds, 'arms')}% · "
           f"walking speed −{trauma.impairment(wounds, 'legs')}%")
    urgent = [w for w in wounds if any(trauma.treatments(w))]
    if urgent:
        yield f"Treat wounds · {len(urgent)} need care"


def records(state):
    if not state.player_wounds:
        yield "No significant wounds."
        return
    for i, w in enumerate(state.player_wounds, 1):
        part = w.get("part", "unlocated").replace("_", " ").title()
        if trauma.healed_scar(w):
            yield f"{i}. {part} · healed with {w['scar']}% lasting impairment"
            continue
        yield f"{i}. {part} · {w.get('type', 'injury')} · {w.get('tissue', 'tissue')}"
        yield (f"   Severity {w.get('severity', 0)} · bleed {w.get('bleeding', 0)} · "
               f"infection {w.get('infection', 0)}")
        age = w.get("age_hours", 0)
        if w.get("organ_damage"):
            yield f"   {w['organ'].title()} damage {w['organ_damage']} · watch blood volume"
        if w.get("fracture"):
            if w.get("splinted"):
                yield f"   Braced · {max(0, 72 - age)} h to bone union"
            else:
                yield "   Unstable fracture · risk of lasting impairment"
        if w.get("cleaned") or w.get("bandaged"):
            yield "   " + " · ".join(k for k in ("bandaged", "cleaned") if w.get(k))
        needs = [label for _, label in trauma.treatments(w)]
        yield f"   {age} h · " + (", ".join(needs) if needs else "Food and rest aid recovery")
