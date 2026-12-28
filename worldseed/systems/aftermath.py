"""Offers are read from the defeated resident. No escrow or duplicate inventory."""
from dataclasses import dataclass

from worldseed.entities.components import Inventory
from worldseed.systems import assault_response, fighting, npc_trauma, party, place_knowledge
from worldseed.systems.artifacts import transfer_inventory_metadata
from worldseed.systems.state import NPCState

VERBS = {"finish", "plunder", "press", "release", "accept_goods", "accept_information"}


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
    return (isinstance(npc,NPCState) and npc.alive and npc.hp > 0
            and sim.state.combat_recovery.get(npc.uid,0) > sim.clock.minute)


def yielding(sim, npc):
    return (isinstance(npc,NPCState) and npc.alive and npc.hp > 0
            and npc.uid in assault_response.opponents(sim.state) and not fallen(sim,npc)
            and (npc.hp <= 32 or npc.pain >= 65))


def available(sim, npc):
    from worldseed.systems.encounter import visible
    return (npc and (fallen(sim,npc) or yielding(sim,npc)) and npc.uid not in sim.state.player_party
            and visible(sim,npc,include_fallen=True) and fighting.distance(sim,npc)<=1)


def belongings(sim, npc):
    """Committed cargo is unavailable even when a worker has been interrupted."""
    lots = []
    if not sim.npcs._protected_plan(npc,allow_guard_duty=True):
        reserved = {}
        for delivery in sim.state.household_deliveries.values():
            if delivery.carrier_uid==npc.uid and delivery.status=="carried" and delivery.physical_cargo:
                reserved[delivery.item_id] = reserved.get(delivery.item_id,0) + delivery.quantity
        for iid,count in sorted(npc.inventory.items()):
            if count <= 0 or iid not in sim.registry.items:
                continue
            free = count-reserved.get(iid,0)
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


def _give(sim, npc, lot):
    if lot.purse:
        npc.wealth -= lot.count
    else:
        qty = npc.inventory[lot.item] - lot.count
        if qty:
            npc.inventory[lot.item] = qty
        else:
            del npc.inventory[lot.item]
        for slot in sorted(npc.equipment):
            if npc.equipment[slot] == lot.item:
                if qty:
                    qty -= 1
                else:
                    del npc.equipment[slot]
        transfer_inventory_metadata(sim.state,sim.registry,{lot.item:lot.count},npc.uid,
                                    "player",sim.clock.minute,"Combat settlement")
    sim.entities.get(sim.player_id,Inventory).add(lot.item,lot.count)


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
    until = state.combat_recovery.pop(npc.uid,None)
    if until:
        for wound in npc.wounds:
            if wound.get("blackout_until") == until:
                wound.pop("blackout_until")
    if npc.uid in assault_response.opponents(state):
        # A defender can negotiate their own safety, not speak for the victim.
        assault_response.disengage(state, None if state.tactical_foe==npc.uid else npc.uid)
        party.command(sim,"follow")


def commit(sim, cmd, npc):
    """Each choice is revalidated at arm's reach and consumes one exchange."""
    if cmd.verb not in VERBS or not available(sim,npc):
        return "Move next to the person while they are still down or offering terms."
    down = fallen(sim,npc)
    verb = cmd.verb
    if verb != "release" and down != (verb in {"plunder","press","finish"}):
        return "That choice is no longer available."
    if verb == "finish":
        assault_response.report(sim,npc,"execution")
        sim.state.combat_recovery.pop(npc.uid,None)
        assault_response.disengage(sim.state,npc.uid)
        before = npc.hp
        npc_trauma.injure(sim.npcs,npc,sim.clock.minute,"chest","blunt",before)
        sim.combat._damage_event("dealt",before,"Player","Fallen opponent","blunt","chest")
        text = "You kill the fallen opponent."
    elif verb in {"plunder","accept_goods"}:
        choices = belongings(sim,npc) if down else [concession(sim,npc)]
        lot = next((x for x in choices if x and x.token==cmd.exchange_id),None)
        if not lot:
            return "That offer is no longer available."
        if down:
            assault_response.report(sim,npc,"plunder")
        _give(sim,npc,lot)
        if not down:
            _release(sim,npc)
        text = f"You take {lot.describe(sim)}." if down else f"You accept {lot.describe(sim)} and let them go."
    elif verb in {"press","accept_information"}:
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
