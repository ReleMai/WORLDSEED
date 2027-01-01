"""One physical coffer in the local prison, and one release receipt per sentence."""
from worldseed.entities.components import Inventory
from . import stolen_goods
from .artifacts import transfer_inventory_metadata
from .cargo_state import held
from .interior_furnishing import slot_placement_clear, furniture_dimensions
from .interior_state import InteriorFurniture

ROOMS = {"Evidence room", "Supply store"}
GATE = "@evidence"


def room_in(plan):
    if plan.function == "prison":
        return next((r for r in plan.rooms if r.name in ROOMS), None)


def _coffer(sim, plan):
    """Old prison plans already have a supply room. Keep every existing fixture."""
    room = room_in(plan)
    if not room:
        return None
    uid = plan.uid + ":furnishing:evidence"
    if not any(f.uid == uid for f in plan.furniture):
        piece = "core:ironbound_coffer_piece"
        w,h = furniture_dimensions(piece)
        r = room.rect
        actors = [actor for _, actor in sim.interiors.actors_in_space(plan.uid)]
        for x in range(r.x+r.w-w-450, r.x+399, -500):
            for y in range(r.y+450, r.y+r.h-h-399, 500):
                box = InteriorFurniture(uid,piece,x,y,w,h,plan.owner_uid)
                if slot_placement_clear(plan,box,actors):
                    plan.furniture.append(box)
                    break
            else:
                continue
            break
        else:
            return None
        from .furniture_storage import materialize_storage
        materialize_storage(sim.state,plan,sim.registry)
        sim.interiors._bind_storage(plan)
    c = sim.interiors._storage_by_space.get(plan.uid,{}).get(uid)
    if c:
        c.name = "Watch evidence and sealed effects"
        c.access = "private"
    return c


def deposit(sim, d, plan):
    """Transfer actual goods and their provenance. Money for bail stays accessible."""
    c = _coffer(sim, plan)
    if not c:
        return False
    c.settlement_id = d["town"]
    state = sim.state
    inv = sim.entities.get(sim.player_id, Inventory)
    recipient = "container:" + c.uid
    minute = sim.clock.minute
    receipt = {}
    def weapon(iid):
        return getattr(sim.registry.items.get(iid),"weapon_damage",0)>0

    # Worn goods have no loose inventory copy. Move the exact worn artifact.
    for slot, iid in tuple(state.player_equipment.items()):
        if not weapon(iid) and not stolen_goods.count(state,iid):
            continue
        del state.player_equipment[slot]
        artifact = state.player_equipped_artifacts.pop(slot,"")
        c.items[iid] = c.items.get(iid,0)+1
        if artifact and artifact in state.artifacts:
            sim.artifacts.transfer_uid(artifact,recipient,minute,"Seized by the watch")
            stolen_goods.relocate(state,{iid:1},"player",recipient)
        else:
            transfer_inventory_metadata(state,sim.registry,{iid:1},"player",recipient,
                                        minute,"Seized by the watch")

    def move(stock, owner, keep_clean):
        for iid,n in tuple(stock.items()):
            marked = min(n,stolen_goods.count(state,iid,holder=owner))
            seized = n if weapon(iid) else marked
            # Retain lawful bail money and escape tools. Preserve bulk cargo's
            # clean contents inside its existing physical load.
            amount = seized if keep_clean or iid in {
                "core:copper_coin","core:cell_key","core:lockpick","core:crude_lockpick","core:tempered_lockpick"} else n
            if amount <= 0:
                continue
            if amount > seized:
                receipt[iid] = amount-seized
            stock[iid] -= amount
            if not stock[iid]:
                del stock[iid]
            c.items[iid] = c.items.get(iid,0)+amount
            transfer_inventory_metadata(state,sim.registry,{iid:amount},owner,recipient,minute,
                                        "Registered at the prison")
            if owner != "player":
                stolen_goods.relocate(state,{iid:amount},owner,recipient)
            if iid == "core:cell_key" and marked:
                for post in ("prison","stockade"):
                    if post in d.get("keys",()):
                        d["keys"].remove(post)
                        break

    move(inv.items,"player",False)
    cargo = held(state)
    if cargo:
        move(cargo.items,cargo.uid,True)
        if not cargo.items and cargo.kind in ("bundle","boulder"):
            del state.cargo[cargo.uid]
    state.player_readied_weapon = state.player_held_tool = ""
    state.player_aim_target = ""
    state.player_aim_quality = 0
    # A station coffer's capacity follows the space occupied by its sealed lots.
    for name,field in (("mass_g","capacity_mass_g"),("volume_ml","capacity_volume_ml")):
        used = sum(getattr(sim.registry.items.get(i),name,0)*n for i,n in c.items.items())
        setattr(c,field,max(used,getattr(c,field)))
    d["effects"] = receipt
    d["evidence_box"] = c.uid
    d["evidence_open"] = False
    return True


def return_effects(sim,d):
    """Settle the receipt once. Confiscated weapons and theft claims never return."""
    receipt = d.pop("effects",{})
    if not receipt:
        return
    state = sim.state
    c = state.containers.get("indoor-storage:"+d["evidence_box"])
    if not c:
        return
    owner = "container:"+c.uid
    inv = sim.entities.get(sim.player_id,Inventory)
    for iid,n in receipt.items():
        available = c.items.get(iid,0) - stolen_goods.count(state,iid,holder=owner)
        amount = min(n,available)
        if amount <= 0:
            continue
        c.items[iid] -= amount
        if not c.items[iid]:
            del c.items[iid]
        inv.add(iid,amount)
        transfer_inventory_metadata(state,sim.registry,{iid:amount},owner,"player",
                                    sim.clock.minute,"Released by the watch",move_claims=False)
    sim._message("Your lawful effects are returned. Weapons and stolen goods stay in evidence.")


def open_door(sim, d):
    d["evidence_open"] = True
    witnesses = sim.stealth.witnesses(sim.player_pos,sim.clock.minute,d["town"])
    if witnesses:
        from .justice import _charge
        _charge(sim,d["town"],"breaking_into_evidence",25,sorted(witnesses)[0])
    return "The evidence-room lock opens."
