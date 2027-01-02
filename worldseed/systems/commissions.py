"""Commit a promise, reserve payment, then settle delivered goods exactly once."""
from __future__ import annotations

from worldseed.entities.components import Inventory
from worldseed.systems.artifacts import available_inventory_quantity, transfer_inventory_metadata
from worldseed.systems.commission_offers import issuer, offers
from worldseed.systems.commission_state import HISTORY_LIMIT
from worldseed.systems.household_economy import record_work_trade


def jobs(sim):
    return sorted(sim.state.player_commissions.values(), key=lambda j: (
        j.status != "active", j.deadline if j.status == "active" else -j.closed, j.uid))


def _standing(state, job, success):
    if job.npc:
        npc = state.npcs[job.npc]
        relation = npc.relationships.setdefault("player", {})
        before = relation.get("trust", 0)
        relation["trust"] = max(-100, min(100, before + (3 if success else -1)))
        delta = relation["trust"] - before
        relation["familiarity"] = min(100, relation.get("familiarity", 0) + 2)
        npc.memories.append(dict(type="commission", minute=job.closed, subject="player",
                                 valence=delta, salience=8, item=job.item, outcome=job.status))
        del npc.memories[:-40]
        return f"Trust {delta:+d}"
    if job.faction in state.factions:
        scores = state.player_faction_reputation
        before = scores.get(job.faction, 0)
        scores[job.faction] = max(-100, min(100, before + (2 if success else -1)))
        delta = scores[job.faction] - before
        return f"Faction reputation {delta:+d}"
    return ""


def _close(sim, job, outcome):
    """Release escrow once, with no charge against a second purse."""
    state = sim.state
    if job.status != "active":
        return ""
    job.status = outcome
    job.closed = sim.clock.minute
    success = outcome == "delivered"
    if not success:
        payer = state.npcs.get(job.npc) if job.npc else None
        if not payer or not payer.alive:
            payer = state.settlements.get(job.town)
        if payer:
            payer.wealth += job.copper
        elif job.faction in state.factions:
            state.factions[job.faction].treasury += job.copper
    result = _standing(state, job, success) if outcome in ("delivered", "expired") else ""
    closed = [j for j in jobs(sim) if j.status != "active"]
    for old in closed[HISTORY_LIMIT:]:
        del state.player_commissions[old.uid]
    return result


def expire(sim, *, successor=False):
    """Time boundaries also cover offline play. Never expire a job while browsing."""
    state = sim.state
    for job in tuple(state.player_commissions.values()):
        if job.status != "active":
            continue
        town = state.settlements.get(job.town)
        npc = state.npcs.get(job.npc)
        if (successor or not town or town.population <= 0
                or (job.npc and (not npc or not npc.alive or npc.settlement_id != town.uid))):
            _close(sim, job, "cancelled")
            sim._message(f"Quest from {job.issuer} cancelled. Payment returned.")
        elif sim.clock.minute >= job.deadline:
            result = _close(sim, job, "expired")
            sim._message(f"Quest from {job.issuer} expired. Payment returned. {result}".strip())


def progress(sim, job):
    """Only item requests allow existing goods. Other objectives need evidence."""
    if job.kind in ("gather", "craft"):
        inv = sim.entities.get(sim.player_id, Inventory)
        return available_inventory_quantity(sim.state, inv, job.item)
    return job.progress


def _accept(sim, cmd):
    job = next((q for q in offers(sim, cmd.npc_uid, at_board=True) if q.uid == cmd.uid), None)
    if not job:
        return "This offer is no longer available. Check the issuer, terms and your active quests."
    from .board_text import can_claim
    if not can_claim(sim, job):
        return "Read the notice until you understand the item and quantity."
    payer = sim.state.npcs[job.npc] if job.npc else sim.state.settlements[job.town]
    payer.wealth -= job.copper
    sim.state.player_commissions[job.uid] = job
    return f"Accepted for {job.issuer}. {job.copper}c set aside. See Quests in your Journal."


def _deliver(sim, job):
    state = sim.state
    owner = issuer(sim, job.npc)
    if not owner or owner.uid != (job.npc or job.town):
        return f"Return to {job.issuer} to hand over these goods."
    if job.kind not in ("gather", "craft") and job.progress < job.quantity:
        return f"Finish the requested work first. Recorded {job.progress}/{job.quantity}."
    inv = sim.entities.get(sim.player_id, Inventory)
    if available_inventory_quantity(state, inv, job.item) < job.quantity:
        return "Bring the full quantity in your pack, unequipped."
    town = state.settlements[job.town]
    if job.npc and sim.physical_goods.carry_fit(owner, job.item) < job.quantity:
        return "They have no room to carry this right now. You keep the goods."
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, job.item, job.quantity, job.copper, False):
        return reason
    if not inv.remove(job.item, job.quantity):
        return "Your pack changed before delivery."
    goods = {job.item: job.quantity}
    now = sim.clock.minute
    if job.npc:
        sim.physical_goods.add_to_actor(owner, job.item, job.quantity)
        record_work_trade(state, owner, now, "quest_purchase", job.copper, goods)
    else:
        town.stocks[job.item] = town.stocks.get(job.item, 0) + job.quantity
        town.prices[job.item] = sim.economy._local_price(town, job.item)
    transfer_inventory_metadata(state, sim.registry, goods, "player", owner.uid, now, "Quest delivery")
    sim.economy.record_transaction(town.uid, "personal_commission" if job.npc else "town_commission",
                                   "player", owner.uid, copper_value=job.copper, minute=now, offered=goods)
    inv.add("core:copper_coin", job.copper)
    # For a closed order the history records the amount actually handed over.
    job.progress = job.quantity
    reputation = _close(sim, job, "delivered")
    from .progression import award
    award(sim, 40)
    parts = [f"{job.issuer} received your delivery. Paid {job.copper}c."]
    if reputation:
        parts.append(reputation + ".")
    if job.lesson and job.lesson not in state.player_knowledge:
        sim.crafting.learn(job.lesson)
        parts.append("Learned " + job.lesson.split(":")[-1].replace("_", " ") + ".")
    return " ".join(parts)


def handle(sim, cmd):
    if (type(cmd.actor) is not int or cmd.actor != sim.player_id
            or not isinstance(cmd.uid, str) or not isinstance(cmd.npc_uid, str)):
        return "Only the player may take a quest."
    expire(sim)
    if cmd.action == "accept":
        return _accept(sim, cmd)
    job = sim.state.player_commissions.get(cmd.uid)
    if not job or job.status != "active":
        return "That quest is no longer active."
    if cmd.action == "deliver":
        return _deliver(sim, job)
    if cmd.action == "withdraw":
        _close(sim, job, "withdrawn")
        return "Quest withdrawn. Your goods stay in your pack and the issuer gets their money back."
    return "Unknown quest action."
