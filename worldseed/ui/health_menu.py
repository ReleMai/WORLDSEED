"""Health and equipment inspection. Only valid action choices return commands."""
from worldseed.entities.components import Inventory
from worldseed.systems.trauma import treatments
from worldseed.sim.commands import (
    ClearReadyWeaponCommand, EquipCommand, ReadyWeaponCommand, TreatDiseaseCommand,
    TreatWoundCommand, UnequipCommand,
)
from worldseed.ui.layout import screen_width
from worldseed.ui.screens import equipment_screen, health_screen
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.widgets import select_menu, view_text


def _wound_options(state):
    for i, wound in enumerate(state.player_wounds):
        part = wound.get("part", "?").replace("_", " ")
        options = [effect for _, effect in treatments(wound)]
        if options:
            yield str(i), f"{part} · {', '.join(options)}"


def choose_health_action(ctx, term, *, initial='Anatomy'):
    if hasattr(term,'_floating_feature_shell'):
        from .character_sheet import character_panel
        return character_panel(ctx,term,initial)
    sim, reg, pid = ctx.sim, ctx.registry, ctx.player_id
    inv, state = ctx.entities.get(pid, Inventory), sim.state
    nav = NavigationStack(RouteState("health", "EQUIPMENT / HEALTH"))
    options = [
        ("overview", "Equipment, recovery & wounds"),
        ("diet", "Nutrition, recent servings & illness"),
        ("ready", "Ready a weapon or hold a tool"),
        ("lower", "Lower weapon or tool"),
        ("equip", "Equip armor or clothing"),
        ("unequip", "Unequip slot"),
        ("treat", "Treat bleeding, fractures or infection"),
        ("medicine", "Take medicine · 1 herbal tonic"),
    ]
    titles = dict(options)
    titles["treatment"] = "Select treatment"
    note = ""
    from worldseed.systems.gear_slots import hand_tool
    carried = [reg.items[i] for i, n in inv.items.items() if n > 0 and i in reg.items]
    while True:
        route = nav.current
        step = route.route_id
        if step in ("overview", "diet"):
            width = screen_width(term.size()[0], 100)
            text = health_screen(sim, width) if step == "diet" else equipment_screen(sim, reg, inv, width)
            view_text(term, text, state=route)
            nav.pop()
            continue
        if step == "health":
            rows = options
        elif step == "ready":
            rows = [(i.id, f"{i.name} · {i.weapon_class or i.damage_type} · damage {i.weapon_damage}"
                     f" · reach {i.reach} · range {i.range}") for i in carried if i.weapon_damage > 0]
            rows.extend((i.id, f"{i.name} · held tool") for i in carried if hand_tool(i))
            note = "" if rows else "No carried weapons or tools."
        elif step == "equip":
            rows = [(i.id, f"{i.name} · {i.equip_slot} · armor {i.armor}") for i in carried if i.equip_slot]
            note = "" if rows else "No wearable items in your pack."
        elif step == "unequip":
            rows = [(slot, f"{slot} · {reg.items[iid].name}") for slot, iid in sorted(state.player_equipment.items())
                    if iid in reg.items]
            note = "" if rows else "Nothing equipped."
        elif step == "treat":
            wounds = tuple(state.player_wounds)
            rows = list(_wound_options(state))
            note = "" if rows else "No wounds need field care."
        elif step == "treatment":
            wound = route.payload["wound"]
            index = next((i for i,w in enumerate(state.player_wounds) if w is wound),None)
            if index is None:
                nav.back()
                continue
            needed = list(treatments(wound))
            rows = [(iid, f"{effect} · use 1 {reg.items[iid].name} · {inv.count(iid)} carried")
                    for iid, effect in needed if inv.count(iid)]
            note = " · ".join(f"Need 1 {reg.items[iid].name}" for iid, _ in needed if not inv.count(iid))

        choice = select_menu(term, route.title, rows or [("back", "Back")], state=route, subtitle=note)
        note = ""
        if choice in (None, "back"):
            if not nav.back():
                return None
        elif choice not in dict(rows):
            continue
        elif step == "health":
            if choice == "lower":
                if state.player_readied_weapon or getattr(state,'player_held_tool',''):
                    return ClearReadyWeaponCommand(pid)
                note = "No weapon is readied."
            elif choice == "medicine":
                if not any(uid in state.infections and state.infections[uid].stage == "symptomatic"
                           for uid in state.player_infections):
                    note = "No symptomatic infection."
                elif not inv.count("core:herbal_tonic"):
                    note = "You need 1 herbal tonic."
                else:
                    return TreatDiseaseCommand(pid)
            else:
                nav.push(RouteState(choice, titles[choice]))
        elif step == "treat":
            nav.push(RouteState("treatment", titles["treatment"], payload={"wound": wounds[int(choice)]}))
        elif step == "treatment":
            index = next((i for i,w in enumerate(state.player_wounds) if w is wound),None)
            if index is not None and choice in dict(treatments(wound)):
                return TreatWoundCommand(pid, index, choice)
            nav.back()
        else:
            command = {"ready": ReadyWeaponCommand, "equip": EquipCommand, "unequip": UnequipCommand}[step]
            return command(pid, choice)
