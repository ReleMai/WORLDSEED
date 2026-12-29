"""Read-only field dressing menu. Commands are issued by the action hub."""
from worldseed.systems.fieldcraft import SKILLS, body_mass, carry_limit_kg
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.widgets import select_menu


def preservation_rows(sim):
    def names(items):
        return ' + '.join(f'{n} {sim.registry.items[i].name.lower()}' for i, n in items.items())

    return [(s.id, f'{s.name} · {sim.registry.structures[s.station].name} · '
                   f'{names(s.inputs)} → {names(s.outputs)} ({s.minutes/60:g}h)')
            for s in sim.registry.preservation.values()]


def choose_action(sim, term):
    held = sim.state.carried_carcass
    inside = sim.interiors.player_presence() is not None
    bodies = [] if inside else sim.processing.nearby_carcasses(sim.player_pos)
    if held:
        bodies.insert(0, held)
    rows = []
    for c in bodies:
        sp = sim.registry.species.get(c.species_id)
        status = (["carried"] if c is held else []) + [key for key in ("skinned", "butchered") if getattr(c, key)]
        quality = sim.processing.quality_at(c, sim.clock.minute)
        status.append("spoiled" if quality <= 10 else f"{quality}% quality")
        name = sp.name if sp else c.species_id
        rows.append((c.uid, f"{name} · {body_mass(c, sim.registry)/1000:g} kg · " + ", ".join(status)))
    if not rows:
        select_menu(term, "FIELD DRESSING", [("back", "No carcass in reach. Stand beside a kill or bring one inside.")])
        return None
    nav = NavigationStack(RouteState("carcasses", "FIELD DRESSING"))
    while True:
        uid = select_menu(term, nav.current.title, rows, state=nav.current,
                          subtitle="Carry one body. Use a workbench or butcher table for prime cuts.")
        if not uid:
            return None
        c = next(b for b in bodies if b.uid == uid)
        sp = sim.registry.species.get(c.species_id)
        actions = []
        bench = bool({"core:workbench", "core:butcher_table"} & sim._player_station_ids())
        if c is held and not inside:
            actions.append(("drop", "Set down here"))
        night = sp and 'night' in sp.habitats
        if night and not c.butchered and sp.drops:
            actions.append(("salvage", "Loot the remains"))
        if not held and not night:
            actions.append(("carry", f"Shoulder carcass · up to {carry_limit_kg(sim.state)} kg"))
        if c.embedded_items:
            actions.append(("recover", "Extract embedded projectiles"))
        if sp and not night and sim.processing.quality_at(c, sim.clock.minute) > 10:
            if not c.skinned:
                label = "Pluck plumage" if "core:drake_feathers" in sp.carcass else "Skin before butchering"
                actions.append(("skin", label if not c.hide_ruined else "Try to salvage the damaged hide"))
            if not c.butchered:
                if any(p.get("name") not in c.harvested_parts for p in sp.harvest_parts):
                    actions.append(("anatomy", "Harvest undamaged organs and parts"))
                cut = "Joint prime cuts" if bench and "core:raw_game_meat" in sp.carcass else "Separate meat and fat"
                actions.append(("butcher", f"Butcher · {cut}"))
            else:
                actions.append(("debone", "Debone · finish the carcass and recover embedded gear"))
        label = "At bench" if bench else "In the field"
        summary = " · ".join(f"{k.replace('_', ' ').title()} {sim.player_skill(k)}" for k in SKILLS)
        child = nav.push(RouteState("dress", sp.name if sp else "Carcass"))
        action = select_menu(term, child.title, actions or [("back", "Nothing left to recover" if night else "Set down outside")],
                             state=child, subtitle=f"{label} · {summary}")
        if action and action != "back":
            return uid, action
        nav.pop()
