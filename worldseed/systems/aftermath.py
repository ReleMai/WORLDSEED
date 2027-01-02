"""Offers are read from the defeated resident. No escrow or duplicate inventory."""
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from worldseed.systems import assault_response, fighting, npc_trauma, party, place_knowledge
from worldseed.systems.artifacts import transfer_inventory_metadata
from worldseed.systems.state import NPCState, CreatureState
from worldseed.systems import remains

VERBS = {"restrain", "capture", "loot_body", "extract", "finish", "plunder", "press", "release", "accept_goods", "accept_information"}


@dataclass(frozen=True)
class Lot:
    item: str
    count: int
    purse: bool = False

    @property
    def token(self):
        return f"{'cash' if self.purse else 'item'}:{self.item}:{self.count}"

    def describe(self, sim):
        return f"{self.count} copper" if self.purse else f"{self.count} × {sim.registry.items[self.item].name}"


def fallen(sim, npc):
    return (isinstance(npc,(NPCState,CreatureState)) and getattr(npc,"alive",True) and npc.hp > 0
            and sim.state.combat_recovery.get(npc.uid,0) > sim.clock.minute)


def yielding(sim, npc):
    return (isinstance(npc,NPCState) and npc.alive and npc.hp > 0
            and npc.uid in assault_response.opponents(sim.state) and not fallen(sim,npc)
            and (npc.hp <= 32 or npc.pain >= 65))


def bound(sim,npc):
    return (fallen(sim,npc) and isinstance(npc,NPCState) and
            npc.backstory.get("bound_until")==str(sim.state.combat_recovery[npc.uid]))


def available(sim, npc):
    return (npc and (fallen(sim,npc) or yielding(sim,npc)) and npc.uid not in sim.state.player_party
            and remains.reachable(sim,npc))


def belongings(sim, npc):
    """Committed cargo is unavailable even when a worker has been interrupted."""
    lots = []
    from collections import Counter
    worn = Counter(npc.equipment.values())
    reserved = Counter()
    for delivery in sim.state.household_deliveries.values():
        if delivery.carrier_uid==npc.uid and delivery.status=="carried" and delivery.physical_cargo:
            reserved[delivery.item_id] += delivery.quantity
    # An active consignment may not be debited as personal loot. A work
    # schedule alone never protects a person's own gear or pocket money.
    shipping = any(task.get("shipment_uid") for task in npc.tasks)
    for iid,count in sorted(npc.inventory.items()):
        if count <= 0 or iid not in sim.registry.items:
            continue
        free = min(count,worn[iid]) if shipping else count-reserved[iid]
        if free > 0:
            lots.append(Lot(iid,free))
    if npc.wealth > 0:
        lots.append(Lot("core:copper_coin",npc.wealth,True))
    return lots


def concession(sim, npc):
    """One personal possession, or a share of the purse if hands are empty."""
    lots = belongings(sim,npc)
    if not lots:
        return None
    lot = min(lots,key=lambda lot: (lot.purse,lot.item in npc.equipment.values(),lot.item))
    quantity = max(1,lot.count//2) if lot.purse else 1
    return Lot(lot.item,quantity,lot.purse)


def _give(sim, npc, lot, *, stolen=True, take_worn=False, received=None):
    label = lot.describe(sim)
    if lot.purse:
        npc.wealth -= lot.count
        if received:
            received(lot.item, lot.count)
    else:
        if not npc.alive:
            from .recovered_gear import bind_recovered
            name = bind_recovered(sim, "body", npc.uid, lot.item, lot.count, npc.inventory[lot.item])
            label = f"{lot.count} × {name}"
        if lot.item=="core:cell_key":
            from .outlaws import company
            row=company(sim.state,npc)
            if row and npc.backstory.get("post") in ("prison","stockade"):
                row.setdefault("keys",[]).append(npc.backstory["post"])
        qty = npc.inventory[lot.item] - lot.count
        if qty:
            npc.inventory[lot.item] = qty
        else:
            del npc.inventory[lot.item]
        for slot in sorted(npc.equipment):
            if npc.equipment[slot] == lot.item:
                if qty and not take_worn:
                    qty -= 1
                else:
                    del npc.equipment[slot]
        transfer_inventory_metadata(sim.state,sim.registry,{lot.item:lot.count},npc.uid,
                                    "player",sim.clock.minute,"Combat settlement",received=received)
    sim.entities.get(sim.player_id,Inventory).add(lot.item,lot.count)
    from .stolen_goods import record, relocate
    moved = relocate(sim.state, {lot.item: lot.count}, npc.uid, "player")
    if stolen:
        record(sim, lot.item, lot.count - moved, owner=npc.uid, settlement=npc.settlement_id,
               source="plunder" if npc.alive else "corpse")
    return label


def intelligence(sim, npc):
    """Offer the topic only. Hidden names are disclosed on acceptance."""
    state = sim.state
    for uid in sorted(set(npc.knowledge) | {npc.settlement_id}):
        if uid in state.settlements and uid not in state.discovered_settlements:
            return ("place",uid,"directions to a settlement")
    for uid in sorted(set(npc.parents+npc.children+[npc.spouse_uid])):
        if uid and uid in state.npcs and uid not in state.discovered_npcs:
            return ("kin",uid,"a family contact")
    return ("identity",npc.uid,"their identity and fighting skills")


def _reveal(sim, npc, subject):
    state = sim.state
    kind,uid,_ = subject
    state.discovered_npcs = sorted(set(state.discovered_npcs) | {npc.uid})
    if kind == "place":
        town = state.settlements[uid]
        row = place_knowledge.report(npc,town,sim.clock.minute,"directions")
        place_knowledge.record_reports(state,{uid:row})
        news = f"{npc.name} marked {town.name} on your atlas."
    elif kind == "kin":
        state.discovered_npcs = sorted(set(state.discovered_npcs) | {uid})
        news = f"{npc.name} named {state.npcs[uid].name} as family."
    else:
        job = npc.occupation.replace("_"," ")
        news = f"{npc.name}, {job}. Melee {npc.skills.get('melee',0)}, hunting {npc.skills.get('hunting',0)}."
    if news not in state.player_rumors:
        state.player_rumors.append(news)
        del state.player_rumors[:-40]
    return news


def _release(sim, npc):
    state = sim.state
    npc.backstory.pop("bound_until",None)
    until = state.combat_recovery.pop(npc.uid,None)
    if until:
        for wound in npc.wounds:
            if wound.get("blackout_until") == until:
                wound.pop("blackout_until")
    if npc.uid in assault_response.opponents(state):
        # A defender can negotiate their own safety, not speak for the victim.
        assault_response.disengage(state, None if state.tactical_foe==npc.uid else npc.uid)
        party.command(sim,"follow")


def _take_lots(sim, npc, exchange_id, received, *, problems=None):
    """Validate the entire selection before committing a single debit."""
    available_lots = {lot.token:lot for lot in belongings(sim,npc)}
    tokens = exchange_id.split("|")
    if len(set(tokens))!=len(tokens) or any(key not in available_lots for key in tokens):
        return None
    from .pack_load import refusal
    items = {}
    for key in tokens:
        lot = available_lots[key]
        items[lot.item] = items.get(lot.item,0) + lot.count
    if reason := refusal(sim, items):
        if problems is not None:
            problems.append(reason)
        return None
    labels = []
    for key in tokens:
        # Any matching inventory left over is committed cargo, not a
        # replacement for the worn item that just changed hands.
        labels.append(_give(sim,npc,available_lots[key],take_worn=True,received=received))
    return ", ".join(labels)


def commit(sim, cmd, npc, *, received=None):
    """Each choice is revalidated at arm's reach and consumes one exchange."""
    from .pack_load import refusal
    problems = []
    if cmd.verb == "loot_body":
        if not remains.grave(sim, npc) or not remains.reachable(sim,npc):
            return "The body is no longer within reach."
        taken = _take_lots(sim,npc,cmd.exchange_id,received,problems=problems)
        if not taken:
            return problems[0] if problems else "Those belongings have changed. Check the body again."
        sim._message("You take " + taken + " from the body.")
        return 1
    if cmd.verb not in VERBS or not available(sim,npc):
        return "Move next to the person while they are still down or offering terms."
    down = fallen(sim,npc)
    verb = cmd.verb
    if isinstance(npc, CreatureState):
        if verb == "extract":
            recovered = {}
            for shot in npc.embedded_projectiles:
                iid = shot.get("item_id")
                if iid in sim.registry.items:
                    recovered[iid] = recovered.get(iid,0) + 1
            if not recovered:
                return "There are no embedded projectiles to retrieve."
            if reason := refusal(sim, recovered):
                return reason
            npc.embedded_projectiles.clear()
            inv = sim.entities.get(sim.player_id, Inventory)
            for iid, count in recovered.items():
                inv.add(iid,count)
            from .artifacts import recover_embedded
            recover_embedded(sim.state, sim.registry, npc.uid, recovered, received=received)
            sim._message("Recovered " + ", ".join(f"{n} × {sim.registry.items[i].name}" for i,n in recovered.items()))
            return 1
        if verb == "finish":
            from worldseed.core.rng import PCG32, derive_seed
            rng = PCG32(derive_seed(sim.seed,"finish-creature",sim.turn,npc.uid))
            text = sim.combat.wound_creature(npc,None,sim.turn,"torso",None,npc.hp,"blunt",
                                            "finishing",rng,0)
            sim._message(text)
            return 1
        return "That choice is unavailable for an animal."
    if verb=="restrain":
        if not down or bound(sim,npc):
            return "You can only bind an unrestrained, unconscious person."
        inv=sim.entities.get(sim.player_id,Inventory)
        if not inv.count("core:crude_hand_ties"):
            return "You need hand ties."
        inv.remove("core:crude_hand_ties",1)
        state=sim.state
        before=state.combat_recovery[npc.uid]
        state.combat_recovery[npc.uid]=before+30
        npc.backstory["bound_until"]=str(before+30)
        for wound in npc.wounds:
            if wound.get("blackout_until")==before:
                wound["blackout_until"]=before+30
        sim._message("You tie their hands. They need another 30 minutes to get free.")
        return 1
    if verb == "capture":
        if not down:
            return "They must be unconscious to bind them."
        from .bounty_board import capture
        return capture(sim,npc)
    if verb == "extract":
        return "That choice is unavailable."
    if verb != "release" and down != (verb in {"plunder","press","finish"}):
        return "That choice is no longer available."
    if verb == "finish":
        from .justice import killing
        killing(sim,npc)
        sim.state.combat_recovery.pop(npc.uid,None)
        assault_response.disengage(sim.state,npc.uid)
        before = npc.hp
        npc_trauma.injure(sim.npcs,npc,sim.clock.minute,"chest","blunt",before)
        sim.combat._damage_event("dealt",before,"Player","Fallen opponent","blunt","chest")
        if not npc.alive and npc.uid.startswith(("office:","bandit:")):
            from .frontier_contracts import on_kill
            on_kill(sim,npc)
        text = "You kill the fallen opponent."
    elif verb == "plunder":
        taken = _take_lots(sim,npc,cmd.exchange_id,received,problems=problems)
        if not taken:
            return problems[0] if problems else "That offer is no longer available."
        text = f"You take {taken}."
    elif verb == "accept_goods":
        lot = concession(sim,npc)
        if not lot or lot.token!=cmd.exchange_id:
            return "That offer is no longer available."
        if reason := refusal(sim, {lot.item:lot.count}):
            return reason
        _give(sim,npc,lot,stolen=False)
        _release(sim,npc)
        text = f"You accept {lot.describe(sim)} and let them go."
    elif verb in {"press","accept_information"}:
        from .language import barrier
        if reason := barrier(sim.state,npc):
            return reason
        subject = intelligence(sim,npc)
        if cmd.exchange_id != subject[0]+":"+subject[1]:
            return "That information is no longer on offer."
        if down:
            assault_response.report(sim,npc,"coercion")
        _release(sim,npc)
        text = _reveal(sim,npc,subject)
    else:
        _release(sim,npc)
        text = "You let them go."
    sim._message(text)
    return 1
