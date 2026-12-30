"""Field dressing selection with access to the regular equipment commands."""
from worldseed.entities.components import Inventory
from .quick_equipment import PACK, handle_prompt
from worldseed.systems.fieldcraft import SKILLS, body_mass, carry_limit_kg
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.widgets import select_menu


def preservation_rows(sim):
    def names(items):
        return ' + '.join(f'{n} {sim.registry.items[i].name.lower()}' for i, n in items.items())

    return [(s.id, f'{s.name} · {sim.registry.structures[s.station].name} · '
                   f'{names(s.inputs)} → {names(s.outputs)} ({s.minutes/60:g}h)')
            for s in sim.registry.preservation.values()]


def _bodies(sim):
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
    return held, inside, bodies, rows


def choose_action(sim, term, *, ctx=None):
    nav = NavigationStack(RouteState("carcasses", "FIELD DRESSING"))
    note = ""
    while True:
        held, inside, bodies, rows = _bodies(sim)
        if not rows:
            select_menu(term, "FIELD DRESSING", [("back", "No carcass in reach. Stand beside a kill or bring one inside.")])
            return None
        if not nav.can_go_back:
            uid = select_menu(term, nav.current.title, rows, state=nav.current, equipment=ctx is not None,
                              presentation='field_bodies', presentation_data={'sim':sim},
                              subtitle="Carry one body. Use a workbench or butcher table for prime cuts.")
            if not uid:
                return None
            if ctx and handle_prompt(ctx, term, nav, uid) is not None:
                continue
            selected = next(b for b in bodies if b.uid == uid)
            sp = sim.registry.species.get(selected.species_id)
            nav.push(RouteState("dress", sp.name if sp else "Carcass", payload={"uid": uid}))
        child = nav.current
        uid = child.payload["uid"]
        c = next((body for body in bodies if body.uid == uid), None)
        if not c:
            nav.pop()
            note = ""
            continue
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
        if not actions:
            actions.append(("back", "Nothing left to recover" if night else "Set down outside"))
        if ctx and note:
            actions.append((PACK, "Open pack [I]"))
        detail = note or f"{label} · {summary}"
        data = {}
        if ctx and hasattr(term,'_floating_feature_shell'):
            from .combat_result import _scene, name
            data = dict(name=name(sim,c),status='Dead',detail=f'{body_mass(c,sim.registry)/1000:g} kg · {label}',
                        actors=_scene(sim,c),header='Field dressing',child=True,equipment=True,sim=sim,
                        warning=False,note=detail)
        action = select_menu(term, child.title, actions, state=child, equipment=ctx is not None,
                             presentation='combat_result' if data else '', presentation_data=data,
                             subtitle=detail + (" · [I] Pack" if ctx else ""))
        if not action or action == "back":
            nav.pop()
            note = ""
            continue
        if ctx:
            result = handle_prompt(ctx, term, nav, action)
            if result is not None:
                note = result
                continue
            inv = sim.entities.get(sim.player_id, Inventory)
            if sim.processing.dressing_quality(inv, action, sp) == 0:
                note = "Equip a skinning tool." if action == "skin" else "Equip a cutting tool."
                continue
        return uid, action
