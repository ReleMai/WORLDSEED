"""Player evidence attached to a property. Opening the report makes no discoveries."""

from worldseed.systems.state import CasingIntelState
from worldseed.systems.workshops import STATION_PIECE_ALIASES, WORKSHOP_PROFILES


def _record(sim, prop):
    notes = sim.state.casing_intel.setdefault(prop.uid, CasingIntelState(prop.uid, prop.settlement_id))
    notes.last_observed_minute = int(sim.state.clock_minute)
    return notes


def _owner(sim, intel, prop):
    intel.owner_known = True
    intel.owner_uid = prop.owner_uid
    if prop.owner_uid == prop.settlement_id:
        label = "Town authority"
    elif prop.owner_uid == "player":
        label = "You"
    elif prop.owner_uid in sim.state.npcs:
        label = "Private household"
    else:
        label = "Unknown"
    intel.household_notes["ownership"] = label


def _role(site):
    return site.function.replace("_", " ").title() if site else "Unknown"


def note_entry(sim, plan):
    prop = getattr(sim.state, "properties", {}).get(plan.building_id)
    if not prop:
        return
    intel = _record(sim, prop)
    _owner(sim, intel, prop)
    intel.entrance_known = True
    intel.household_notes["entrance"] = f"{plan.exterior_x}, {plan.exterior_y}"
    intel.household_notes["entry"] = plan.name
    intel.household_notes["use"] = _role(plan)
    intel.household_notes["finish"] = " / ".join(
        value.split(":")[-1].removeprefix("floor_").removeprefix("wall_").replace("_", " ").title() for value in
        (plan.floor_material, plan.wall_material) if value)


def ask_home(sim, uid):
    npc = sim._conversation_target(uid, notify=False)
    if npc is None or uid not in sim.state.introduced_npcs:
        return "Introduce yourself to a nearby resident first."
    from .language import barrier
    if reason := barrier(sim.state,npc):
        return reason
    prop = sim.state.properties.get(npc.home_id)
    if not prop or prop.settlement_id != npc.settlement_id:
        return "I have no settled address here."
    site = sim.settlement_physicalization.structure_by_id(prop.uid)
    if not site or site.destroyed:
        return "My home is no longer here."
    intel = _record(sim, prop)
    _owner(sim, intel, prop)
    notes = intel.household_notes
    intel.occupant_uids = sorted(set(intel.occupant_uids) | {uid})
    notes["resident"] = uid
    notes["occupation"] = npc.occupation.replace("_", " ").title()
    notes["use"] = _role(site)
    duties = sim.settlement_physicalization.structure_by_id(npc.workplace_id) if npc.workplace_id else None
    notes["work"] = _role(duties) if duties and not duties.destroyed else "No fixed workplace"
    tool = sim.registry.items.get(npc.equipment.get("hand", ""))
    notes["tool"] = tool.name if tool else "No tool in hand"
    if site.entrance:
        intel.entrance_known = True
        notes["entrance"] = f"{site.entrance[0]}, {site.entrance[1]}"
    if prop.owner_uid == uid:
        notes["capacity"] = str(prop.capacity)
        notes["residents"] = str(len(prop.occupants))
        notes["value"] = str(prop.value) + " copper"
        notes["rent"] = str(prop.rent) + " copper"
    address = " near " + notes["entrance"] if notes.get("entrance") else ""
    work = f" at the {notes['work'].lower()}" if duties and not duties.destroyed else ""
    role = notes["occupation"].lower()
    article = "an" if role.startswith(tuple("aeiou")) else "a"
    return f"I live in the {notes['use'].lower()}{address}. I work as {article} {role}{work}."


def investigate(sim, furniture_uid):
    """Called by an explicit inspection or opening, never by a hover or report."""
    plan = sim.interiors.current_plan()
    if not plan or not sim.interiors.furniture_in_reach(furniture_uid):
        return "Move closer to investigate."
    prop = sim.state.properties.get(plan.building_id)
    if prop:
        intel = _record(sim, prop)
    elif plan.owner_uid == "player":
        intel = sim.state.casing_intel.setdefault(plan.building_id,
                        CasingIntelState(plan.building_id, "", owner_uid="player", owner_known=True))
    else:
        return "This furnishing has no registered property."
    fixture = next(f for f in plan.furniture if f.uid == furniture_uid)
    station = STATION_PIECE_ALIASES.get(fixture.piece_id)
    profile = WORKSHOP_PROFILES.get(station)
    if profile:
        intel.household_notes["station:"+station] = profile.title.title()
    store = sim.interiors.container_for_furniture(furniture_uid)
    if store is not None and store.property_id == plan.building_id:
        blocked = sim.property_storage.blocks_actor(store, "player")
        if store.uid not in intel.storage_notes and len(intel.storage_notes) >= 128:
            oldest = min(intel.storage_notes, key=lambda key: (intel.storage_notes[key]["minute"], key))
            del intel.storage_notes[oldest]
        intel.storage_notes[store.uid] = dict(
            name=store.name or "Storage", minute=int(sim.state.clock_minute),
            locked=blocked, floor=plan.floor_index + 1,
            items={} if blocked else {iid:amount for iid,amount in store.items.items() if amount > 0},
        )
        if blocked:
            return "The lock conceals the contents."
    return "Added to your household notes."


def valid_notes(row):
    facts = row.get("household_notes", {})
    stores = row.get("storage_notes", {})
    if (not isinstance(facts, dict) or len(facts) > 128 or not isinstance(stores, dict) or len(stores) > 128
            or any(not isinstance(k, str) or not isinstance(v, str) for k,v in facts.items())):
        return False
    for key, snapshot in stores.items():
        if (not isinstance(key, str) or not isinstance(snapshot, dict)
                or type(snapshot.get("locked")) is not bool or type(snapshot.get("minute")) is not int
                or not isinstance(snapshot.get("name"), str) or type(snapshot.get("floor")) is not int
                or not 1 <= snapshot["floor"] <= 3
                or not isinstance(snapshot.get("items"), dict) or snapshot["locked"] and snapshot["items"]
                or any(not isinstance(iid, str) or type(q) is not int or q <= 0
                       for iid,q in snapshot["items"].items())):
            return False
    return True
