"""Health and equipment inspection. Only valid action choices return commands."""
from worldseed.entities.components import Inventory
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
        bleeding = int(wound.get("bleeding", 0))
        fracture = wound.get("fracture") and not wound.get("splinted")
        if bleeding or fracture:
            label = f"{part} · bleeding {bleeding}" + (" · fracture" if fracture else "")
            yield str(i), label


def choose_health_action(ctx, term):
    sim, reg, pid = ctx.sim, ctx.registry, ctx.player_id
    inv, state = ctx.entities.get(pid, Inventory), sim.state
    nav = NavigationStack(RouteState("health", "EQUIPMENT / HEALTH"))
    options = [
        ("overview", "Equipment, recovery & wounds"),
        ("diet", "Nutrition, recent servings & illness"),
        ("ready", "Ready a carried weapon"),
        ("lower", "Lower readied weapon"),
        ("equip", "Equip armor or clothing"),
        ("unequip", "Unequip slot"),
        ("treat", "Treat bleeding or a fracture"),
        ("medicine", "Take medicine · 1 herbal tonic"),
    ]
    titles = dict(options)
    titles["treatment"] = "Select treatment"
    note = ""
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
            note = "" if rows else "No carried weapons."
        elif step == "equip":
            rows = [(i.id, f"{i.name} · {i.equip_slot} · armor {i.armor}") for i in carried if i.equip_slot]
            note = "" if rows else "No wearable items in your pack."
        elif step == "unequip":
            rows = [(slot, f"{slot} · {reg.items[iid].name}") for slot, iid in sorted(state.player_equipment.items())
                    if iid in reg.items]
            note = "" if rows else "Nothing equipped."
        elif step == "treat":
            rows = list(_wound_options(state))
            note = "" if rows else "No active bleeding or unsplinted fracture."
        elif step == "treatment":
            wound = state.player_wounds[route.payload["index"]]
            needed = []
            if wound.get("bleeding", 0):
                needed.append(("core:bandage", "Stop bleeding"))
            if wound.get("fracture") and not wound.get("splinted"):
                needed.append(("core:splint", "Brace fracture"))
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
                if state.player_readied_weapon:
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
            nav.push(RouteState("treatment", titles["treatment"], payload={"index": int(choice)}))
        elif step == "treatment":
            return TreatWoundCommand(pid, route.payload["index"], choice)
        else:
            command = {"ready": ReadyWeaponCommand, "equip": EquipCommand, "unequip": UnequipCommand}[step]
            return command(pid, choice)
