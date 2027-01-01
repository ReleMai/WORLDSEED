"""Both renderers and command validation use the same physical gate aperture."""
from worldseed.entities.components import Inventory
from . import custody, prisoner_promises, watch_evidence
from .outlaws import COIN, active
from .progression import award


def bounds(plan, room):
    if plan.function=="prison" and room.name in watch_evidence.ROOMS:
        from .trade_interiors import doorway
        return doorway(plan,room)
    if room.name not in ("Cell A", "Cell B"):
        return None
    r = room.rect
    x = r.x + r.w if r.x < plan.width // 2 else r.x
    y = r.y + r.h // 2
    spans = [(w.y, w.y+w.h) for w in plan.walls if w.x <= x < w.x+w.w and w.h > w.w]
    north = max((b for a,b in spans if r.y < b <= y), default=None)
    south = min((a for a,b in spans if y <= a < r.y+r.h), default=None)
    if north is not None and south is not None and south > north:
        return x-345, north, x+345, south


def locate(sim, room_id):
    from .interiors import segment_clear
    plan = sim.interiors.current_plan()
    actor = sim.interiors.player_presence()
    if not actor or not plan or plan.function not in ("prison", "stockade"):
        return None
    room = next((r for r in plan.rooms if r.uid == room_id), None)
    aperture = bounds(plan, room) if room else None
    if not aperture:
        return None
    a, b, c, e = aperture
    x, y = (a + c) // 2, (b + e) // 2
    if ((actor.x-x)**2 + (actor.y-y)**2 > 1800**2
            or not segment_clear(plan, (actor.x, actor.y), (x, y), radius=1)):
        return None
    d = next((r for r in active(sim) if r["sites"].get(plan.function) == plan.building_id), None)
    if d:
        if room.name in watch_evidence.ROOMS:
            return d, "" if d.get("evidence_open") else watch_evidence.GATE
        uid = next((u for u, row in d["captives"].items()
                    if row["site"] == plan.function and row["room"] == room_id), "")
        return d, uid


def options(sim, room_id):
    location = locate(sim, room_id)
    if not location:
        return []
    d, uid = location
    if uid==watch_evidence.GATE:
        return [("unlock","Use the keeper’s key on evidence"),("pick","Pick the evidence-room lock")]
    if not uid:
        return [("inspect", "Inspect open gate")]
    result = [("unlock", "Use the keeper’s key"), ("pick", "Pick the cell lock")]
    result.append(("bail", "Post bail · 40c") if uid == "player" else ("ransom", "Pay ransom · 35c"))
    return result


def resolve(sim, room_id, action):
    location = locate(sim, room_id)
    if not location or action not in dict(options(sim, room_id)):
        return "Move next to the cell gate and check the lock again."
    if action == "inspect":
        return "The gate is open."
    return free(sim, *location, action)


def free(sim, d, uid, action, *, opened=False):
    if uid == watch_evidence.GATE:
        if action == "pick" and opened:
            return watch_evidence.open_door(sim,d)
        if (action=="unlock" and "prison" in d.get("keys",())
                and sim.entities.get(sim.player_id, Inventory).count("core:cell_key")):
            d["evidence_open"]=True
            return "The evidence room opens with the keeper's key."
        return "The evidence room needs a local key or a successful pick."
    if uid not in d["captives"]:
        return "That cell is already open."
    inv = sim.entities.get(sim.player_id, Inventory)
    site = d["captives"][uid]["site"]
    town = sim.state.settlements[d["town"]]
    if action == "unlock":
        if site not in d.get("keys", ()) or not inv.count("core:cell_key"):
            return "This lock needs the local keeper’s key."
    elif action == "pick":
        if not opened:
            # Compatibility with old, single-use gate commands.
            from .lockpicking import tool, missing, learn
            pick=tool(sim.state,inv)
            if not pick or not inv.remove(pick,1):
                return missing(inv, sim.state)
            learn(sim,True)
    elif action == "bail" and uid == "player":
        if not inv.remove(COIN, 40):
            return "Bail requires 40 copper."
        town.wealth += 40
        d["heat"] = 0
    elif action in ("release", "ransom") and uid != "player":
        if not inv.remove(COIN, 35):
            return "You need 35 copper."
        if site == "prison":
            town.wealth += 35
        else:
            sim.state.factions[d["faction"]].treasury += 35
    else:
        return "The keeper refuses those terms."
    custody.release(sim, d, uid)
    if action in ("unlock", "pick"):
        if site == "prison":
            d["heat"] = min(100, d["heat"] + 25)
        else:
            sim.state.player_faction_reputation[d["faction"]] = -40
            d["truce"] = 0
    if uid == "player":
        return "Bail paid. The cell is open." if action == "bail" else "The lock opens. You escape the cell."
    if uid == d.get("poacher"):
        rep = sim.state.player_faction_reputation
        rep[d["faction"]] = min(100, rep.get(d["faction"], 0) + 15)
    award(sim, 15)
    return "The lock opens. The prisoner goes free." + prisoner_promises.fulfill(sim, d, uid)
