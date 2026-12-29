"""Retained terms, inventory and irreversible-choice prompts. No simulation writes."""
from worldseed.sim.commands import TacticalCommand
from worldseed.systems import aftermath, encounter
from .session import NavigationStack, RouteState
from .widgets import select_menu


def choose(term, sim, npc, nav=None):
    if not aftermath.available(sim,npc):
        return None
    down = aftermath.fallen(sim,npc)
    nav = nav or NavigationStack(RouteState("contact","Contact"))
    parent_depth = nav.depth
    name = encounter.label(sim,npc)
    title = f"{name} · Unconscious" if down else f"{name} · Terms of surrender"
    nav.push(RouteState("terms",title))
    from worldseed.systems.language import barrier
    language_note = barrier(sim.state,npc)
    if not language_note:
        kind, uid, topic = aftermath.intelligence(sim,npc)
    offer = None if down else aftermath.concession(sim,npc)
    loot = {lot.token:lot for lot in aftermath.belongings(sim,npc)} if down else {}
    try:
        while nav.depth > parent_depth:
            current = nav.current
            if current.route_id == "loot":
                note = "Take one stack. Witnesses can report the theft."
                rows = [(k,lot.describe(sim)) for k,lot in loot.items()]
            elif current.route_id == "finish":
                note = "This kills the person. Witnesses can report you."
                rows = [("back","Stay your hand"),("confirm","Finish them off")]
            elif down:
                remaining = sim.state.combat_recovery[npc.uid]-sim.clock.minute
                note = f"{remaining} min until they wake. Forcing an answer wakes them and risks an assault charge."
                rows = [("release","Help them up and let them go")]
                if loot:
                    rows.append(("loot","Loot their belongings"))
                if not language_note:
                    rows.append(("press",f"Press for information · {topic}"))
                rows.append(("finish","Finish them off…"))
            else:
                note = ("Accept a bargain to end the confrontation." if sim.state.tactical_foe==npc.uid
                        else "This defender will withdraw. Others may still fight.")
                rows = []
                if offer:
                    rows.append(("accept_goods",f"Accept {offer.describe(sim)}"))
                if not language_note:
                    rows.append(("accept_information",f"Ask for {topic}"))
                rows.append(("release","Let them go empty-handed"))
            if language_note and current.route_id == "terms":
                note += " " + language_note
            key = select_menu(term,current.title,rows,state=current,subtitle=note,
                              breadcrumb=" › ".join(r.title for r in nav._stack[:-1]))
            if key is None or key == "back":
                nav.back()
                continue
            if key not in dict(rows):
                continue
            if key == "loot":
                nav.push(RouteState("loot","Belongings"))
                continue
            if key == "finish":
                nav.push(RouteState("finish","End their life?"))
                continue
            token = ""
            if current.route_id == "loot":
                token,key = key,"plunder"
            elif key == "confirm":
                key = "finish"
            elif key == "accept_goods":
                token = offer.token
            elif key in ("press","accept_information"):
                token = kind+":"+uid
            return TacticalCommand(sim.player_id,npc.uid,key,exchange_id=token)
    finally:
        while nav.depth > parent_depth:
            nav.back()
