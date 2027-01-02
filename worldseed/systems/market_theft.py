"""Observed market sleight of hand. A quote never advances the attempt stream."""
from dataclasses import dataclass

from worldseed.systems.talents import effective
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


def quote(sim, settlement_id, item_id, amount=1):
    """Return the chance of taking the selected lot without being recognized."""
    state = sim.state
    if state.player_hunting_stance != "stalk":
        return TheftQuote(reason="Select Sneak mode before attempting theft.")
    town = state.settlements.get(settlement_id)
    if not town or town.population <= 0:
        return TheftQuote(reason="That market is unavailable.")
    if type(amount) is not int or amount <= 0:
        return TheftQuote(reason="Choose a positive whole quantity.")
    item = sim.registry.items.get(item_id)
    if item is None:
        return TheftQuote(reason="That market good is invalid.")
    if town.stocks.get(item_id, 0) < amount:
        return TheftQuote(reason="That quantity is not present in the market.")
    if "player" in state.interior_actors:
        return TheftQuote(reason="Approach the market from outside.")
    physical = sim.settlement_physicalization
    target = physical.destination_for_function(town.uid, ("market",))
    if target is None:
        return TheftQuote(reason="There is no physical market here to steal from.")
    player = sim.player_pos
    if target.z != player.z or abs(target.x-player.x)+abs(target.y-player.y) > 2:
        return TheftQuote(reason="Move closer to the market goods.")
    if abs(target.x-player.x)+abs(target.y-player.y) == 2:
        # Reaching across a corner needs a free side. Never pass goods through a wall.
        handholds = (player.moved(dx,dy) for dx,dy in ((0,-1),(-1,0),(1,0),(0,1)))
        if not any(abs(p.x-target.x)+abs(p.y-target.y)==1 and physical.passable(p)
                   and sim.building.passable(p, True)
                   and not natural_obstruction(sim.resources,physical,p,"blocks_movement")
                   for p in handholds):
            return TheftQuote(reason="Move where you can reach the market goods.")
    plan = physical.skeleton_for(town.uid)
    from .npc_commerce import market_priority
    market = next((s for s in sorted(plan.structures, key=lambda s: market_priority(plan, s))
                   if s.function == "market" and not s.destroyed
                   and physical.destination_for(s.uid) == target), None) if plan else None
    if market is None:
        return TheftQuote(reason="That market's property record is unavailable.")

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
        return TheftQuote(100-slip, property_id=market.uid, fumble_percent=slip)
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
    return TheftQuote(unwatched-fumble, property_id=market.uid, witnesses=witnesses,
                      fumble_percent=fumble)


def attempt(sim, cmd):
    from worldseed.entities.components import Inventory
    from worldseed.systems.artifacts import transfer_inventory_metadata

    if type(cmd.actor) is not int or cmd.actor != getattr(sim, "player_id", cmd.actor):
        return "Only the player can take market goods."
    offer = quote(sim, cmd.settlement_id, cmd.item_id, cmd.amount)
    if not offer.can_attempt:
        return offer.reason
    state, minute = sim.state, sim.clock.minute
    town = state.settlements[cmd.settlement_id]
    from .rummage import disturb
    disturb(sim,cmd)
    # Time and command turns advance on a real attempt, including a failed lift.
    # Inspecting a quote or loading the same checkpoint cannot reroll it.
    roll = hash_u64(getattr(sim, "seed", b""), "market-sleight", town.uid,
                    minute, getattr(sim,"turn",0), state.next_uid, cmd.item_id, cmd.amount) % 100
    if offer.success_percent <= roll < offer.success_percent+offer.fumble_percent:
        return "You fumble the lift. The goods stay on the stall."
    seen = offer.witnesses if roll >= offer.success_percent else ()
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
    from .skills import practice
    practice(sim, "stealth", 3)
    practice(sim, "stealing", 3)
    from .stolen_goods import record
    record(sim, cmd.item_id, cmd.amount, owner=owner, settlement=town.uid, source="market",
           origin=offer.property_id, witness_uids=seen)
    result = "The theft was witnessed." if seen else "No witness is apparent."
    return f"You take {cmd.amount} {sim.registry.items[cmd.item_id].name} without paying. {result}"
