"""Observed market sleight of hand. A quote never advances the attempt stream."""
from dataclasses import dataclass

from worldseed.systems.talents import effective
from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from worldseed.systems.illumination import Q
from worldseed.systems.stealth_rules import natural_obstruction


@dataclass(frozen=True, slots=True)
class TheftQuote:
    success_percent: int = 0
    reason: str = ""
    property_id: str = ""
    witnesses: tuple[str, ...] = ()
    fumble_percent: int = 0

    @property
    def can_attempt(self):
        return not self.reason

    @property
    def detection_percent(self):
        return 100 - self.success_percent - self.fumble_percent if self.can_attempt else 0


def reach(sim, town, market_uid=""):
    """Resolve the actual selling surface before opening a chest and again on delivery."""
    if sim.state.player_hunting_stance != "stalk":
        return TheftQuote(reason="Select Sneak mode before attempting theft.")
    if not town or town.population <= 0:
        return TheftQuote(reason="That market is unavailable.")
    if "player" in sim.state.interior_actors:
        return TheftQuote(reason="Approach the market from outside.")
    physical = sim.settlement_physicalization
    plan = physical.skeleton_for(town.uid)
    if plan is None:
        return TheftQuote(reason="There is no physical market here to steal from.")
    from .npc_commerce import market_priority
    sites = (s for s in plan.structures if s.function == "market" and not s.destroyed)
    if market_uid:
        market = next((s for s in sites if s.uid == market_uid), None)
    else:
        hall = physical.destination_for_function(town.uid, ("market",))
        market = next((s for s in sorted(sites, key=lambda s: market_priority(plan, s))
                       if hall and physical.destination_for(s.uid) == hall), None)
    if market is None:
        return TheftQuote(reason="That market's property record is unavailable.")
    # An open stall can be approached from any side. An enclosed market
    # still requires its entrance, even when its rear wall is closer.
    if market.building_form == "street_stall":
        targets = (WorldPos(x,y,0) for x,y in market.footprint)
    else:
        targets = (physical.destination_for(market.uid),)
    player = sim.player_pos
    reason = "Move closer to the market goods."
    for target in targets:
        if target is None or target.z != player.z:
            continue
        distance = abs(target.x-player.x)+abs(target.y-player.y)
        if distance > 2:
            continue
        if distance <= 1:
            return TheftQuote(property_id=market.uid)
        # Reaching across a corner needs a free side. Never pass goods through a wall.
        handholds = (player.moved(dx,dy) for dx,dy in ((0,-1),(-1,0),(1,0),(0,1)))
        if any(abs(p.x-target.x)+abs(p.y-target.y)==1 and physical.passable(p)
                   and sim.building.passable(p, True)
                   and not natural_obstruction(sim.resources,physical,p,"blocks_movement")
                   for p in handholds):
            return TheftQuote(property_id=market.uid)
        reason = "Move where you can reach the market goods."
    return TheftQuote(reason=reason)


def quote(sim, settlement_id, item_id, amount=1, *, market_uid=""):
    """Return the chance of taking the selected lot without being recognized."""
    state = sim.state
    town = state.settlements.get(settlement_id)
    access = reach(sim,town,market_uid)
    if not access.can_attempt:
        return access
    if type(amount) is not int or amount <= 0:
        return TheftQuote(reason="Choose a positive whole quantity.")
    item = sim.registry.items.get(item_id)
    if item is None:
        return TheftQuote(reason="That market good is invalid.")
    if town.stocks.get(item_id, 0) < amount:
        return TheftQuote(reason="That quantity is not present in the market.")
    player = sim.player_pos

    # Only actual witnesses in this settlement can report a theft. Other
    # towns, sleeping residents, walls and different floors confer no risk.
    status = getattr(sim.stealth, "status", None)
    view = status(player, sim.clock.minute) if status else {}
    if view:
        witnesses = tuple(uid for uid in view["seen_by"] if state.npcs[uid].settlement_id == town.uid)
    else:
        witnesses = tuple(sim.stealth.witnesses(player, sim.clock.minute, town.uid))
    skill = min(12, effective(state, "stealth"))
    agility = state.player_attributes.get("agility", 5)
    trading = min(10, effective(state, "trading"))
    bulk = min(55, (amount-1)*2 + item.mass_g*amount//500 + item.volume_ml*amount//1000)
    from .field_traits import ranks
    rank=ranks(state,"stealth")
    bulk=max(0,bulk-rank("bulk"))
    # Even an empty stall does not make a heavy or awkward load effortless.
    slip = max(2, min(95, 23 + bulk - rank("slip") - 2*skill - trading - 2*(agility-5)))
    if not witnesses:
        return TheftQuote(100-slip, property_id=access.property_id, fumble_percent=slip)
    watchers = [state.npcs[uid] for uid in witnesses]
    pressure = max((22-rank("guard") if n.occupation == "guard" else 10 if n.occupation == "merchant" else 0)
                   + min(15, 2 * max(n.skills.get(k, 0) for k in ("hunting","perception","guard","stealth")))
                   + (15 if abs(n.x-player.x)+abs(n.y-player.y) <= 1 else 0) for n in watchers)
    detection = (31 + pressure + view.get("target_light", Q)*20//Q + bulk//2
                 + max(0,min(20, (len(watchers)-1)*8)-rank("crowd"))
                 + max(0,state.player_crime_heat.get(town.uid, 0)//6-rank("heat"))
                 - 5*skill - 2*(agility-5) - trading - view.get("gear_bonus", 0))
    unwatched = 100 - min(100,max(5,detection))
    fumble = (unwatched * slip + 50) // 100
    return TheftQuote(unwatched-fumble, property_id=access.property_id, witnesses=witnesses,
                      fumble_percent=fumble)


def attempt(sim, cmd):
    from worldseed.entities.components import Inventory
    from worldseed.systems.artifacts import transfer_inventory_metadata

    if type(cmd.actor) is not int or cmd.actor != getattr(sim, "player_id", cmd.actor):
        return "Only the player can take market goods."
    if cmd.via_minigame and cmd.amount != 1:
        return "You can lift only one piece at a time."
    offer = quote(sim, cmd.settlement_id, cmd.item_id, cmd.amount, market_uid=cmd.market_uid)
    if not offer.can_attempt:
        return offer.reason
    from .pack_load import refusal
    if reason := refusal(sim, {cmd.item_id:cmd.amount}):
        return reason
    state, minute = sim.state, sim.clock.minute
    town = state.settlements[cmd.settlement_id]
    from .rummage import disturb
    disturb(sim,cmd)
    from .skills import practice
    # The manual lift already resolved handling. A watcher can still see it.
    roll = hash_u64(getattr(sim, "seed", b""), "market-sleight", town.uid,
                    minute, getattr(sim,"turn",0), state.next_uid, cmd.item_id, cmd.amount) % 100
    detected_at = offer.success_percent+offer.fumble_percent
    if not cmd.via_minigame and offer.success_percent <= roll < detected_at:
        practice(sim, "stealing", 1)
        return "You fumble the lift. The goods stay on the stall."
    seen = offer.witnesses if roll >= detected_at else ()
    inv = sim.entities.get(cmd.actor, Inventory)
    owner = sim.civics.owner_for_structure(town.uid, offer.property_id) or town.uid
    town.stocks[cmd.item_id] -= cmd.amount
    inv.add(cmd.item_id, cmd.amount)
    if cmd.item_id == "core:book":
        from worldseed.systems.household_goods import trade_books
        trade_books(sim, town, cmd.amount, buy=True)
    else:
        transfer_inventory_metadata(state, sim.registry, {cmd.item_id:cmd.amount}, town.uid,
                                    "player", minute, "Taken from market stock")
    sim.economy.record_theft(town.uid, "player", owner, cmd.item_id, cmd.amount, minute,
                             witnessed=bool(seen), property_id=offer.property_id,
                             source_kind="market", witness_uids=seen)
    practice(sim, "stealth", 3)
    practice(sim, "stealing", 6 if cmd.via_minigame else 3)
    from .stolen_goods import record
    record(sim, cmd.item_id, cmd.amount, owner=owner, settlement=town.uid, source="market",
           origin=offer.property_id, witness_uids=seen)
    result = "The theft was witnessed." if seen else "No witness is apparent."
    return f"You take {cmd.amount} {sim.registry.items[cmd.item_id].name} without paying. {result}"
