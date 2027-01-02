"""Washing consumes physically present basin or pack supplies."""
from worldseed.entities.components import Inventory,Vitals
from .trauma import apply_care, treatments


def wash(system, uid):
    sim = system.sim
    plan = system.current_plan()
    basin = next((f for f in plan.furniture if f.uid==uid and f.piece_id=="core:washbasin_piece"),None)
    if not basin or not system.furniture_in_reach(uid,1500):
        return "Stand beside the washbasin."
    store = system.container_for_furniture(uid)
    if store and sim.property_storage.blocks_actor(store,"player"):
        return "The basin supplies are locked."
    inv = sim.entities.get(sim.player_id,Inventory)
    supplies = store.items if store else {}
    needed = ("core:clean_water","core:soap")
    missing = [item for item in needed if not (supplies.get(item,0) or inv.items.get(item,0))]
    if missing:
        return "Bring "+ " and ".join(sim.registry.items[item].name.lower() for item in missing)+"."
    for item in needed:
        if supplies.get(item,0)>0:
            supplies[item]-=1
            if not supplies[item]:
                del supplies[item]
        else:
            inv.remove(item,1)
    getattr(sim.state, "mood_until", {}).pop("grime",None)
    wound = max((w for w in sim.state.player_wounds if "core:soap" in dict(treatments(w))),
                key=lambda w:w.get("infection",0),default=None)
    if wound is not None:
        return apply_care(wound,"core:soap",sim.player_skill("medicine"),state=sim.state)
    vitals = sim.entities.get(sim.player_id,Vitals)
    vitals.pain = max(0,vitals.pain-1)
    return "You wash with clean water and soap. The cool water eases your aches."
