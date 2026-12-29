"""A uniform is the wearer's real coat. Its maker and dye survive transfers."""
from worldseed.core.rng import hash_u64
from . import stolen_goods


def color(faction_id):
    if not faction_id:
        return (156, 154, 131)
    import colorsys
    hue = hash_u64(b"heraldry", "livery", faction_id) % 360
    return tuple(round(x * 255) for x in colorsys.hsv_to_rgb(hue / 360, .63, .82))


def faction(sim, npc):
    town = sim.state.settlements.get(npc.settlement_id)
    return npc.faction_id or (town.faction_id if town else "")


def issue(sim, npc):
    """Bind one existing uniform to an individual artifact, without adding stock."""
    issue_coat(sim.state,sim.registry,sim.artifacts,npc,faction(sim,npc),sim.clock.minute)


def issue_coat(state,registry,artifacts,npc,fid,minute):
    if npc.backstory.get("uniform"):
        return
    coat = npc.equipment.get("body")
    if not fid or not coat or not npc.inventory.get(coat):
        return
    maker = state.factions.get(fid)
    if not maker:
        return
    instance = artifacts.create(coat, npc.uid, minute, 55, owner=npc.uid)
    instance.name = f"{maker.name} · {registry.items[coat].name}"
    instance.components["body"]["livery"] = fid
    npc.backstory["uniform"] = instance.uid


def _colors(state, npc=None):
    if npc is not None:
        uid = npc.backstory.get("uniform")
        item = npc.equipment.get("body")
    else:
        uid = getattr(state, "player_equipped_artifacts", {}).get("body")
        item = getattr(state, "player_equipment", {}).get("body")
    if not item:
        return ""
    artifact = getattr(state, "artifacts", {}).get(uid)
    if (artifact and artifact.base_item == item and artifact.condition > 0 and
            artifact.owner == (npc.uid if npc else 'player')):
        return artifact.components.get("body", {}).get("livery", "")
    if npc is not None:
        # A wagon escort's hired uniform is independent of the town watch.
        if npc.uid.startswith("escort:"):
            return ""
        return npc.faction_id if npc.occupation in ("guard","scout","general","warden") else ""
    for lot in stolen_goods.records(state):
        if lot["item_id"] == item and lot["faction"]:
            return lot["faction"]
    if item in ("core:patched_jerkin", "core:rook_mail") and getattr(state,'frontier',None):
        return next((fid for fid,rep in getattr(state,"player_faction_reputation",{}).items()
                     if rep>0 and fid.startswith("road:") and state.frontier.get(fid[5:],{}).get("member")), "")
    return ""


def worn_color(state, npc=None):
    fid = _colors(state, npc)
    return color(fid) if fid else None


def disguise(sim):
    return _colors(sim.state)
