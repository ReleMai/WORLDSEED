"""A caller can request a delivery from a leader, then pay at a known market."""
from worldseed.entities.components import Inventory
from .caravan_orders import ceiling, eligible, post, transfer
from .caravan_order_state import LIFETIME

COIN = "core:copper_coin"


def counter_here(sim, town):
    if (sim.player_pos.z or "player" in sim.state.interior_actors
            or town.uid not in sim.state.discovered_settlements):
        return False
    physical = sim.settlement_physicalization
    if town.uid not in getattr(physical, "active_settlement_ids", ()):
        return False
    market = physical.destination_for_function(town.uid, ("market",))
    p = sim.player_pos
    return bool(market and market.z == 0 and abs(market.x-p.x)+abs(market.y-p.y) <= 4)


def endpoints(sim, uid):
    from .caravan_trade import visible_caravans
    train = sim.state.caravans.get(uid)
    if (not train or not train.leader or train.status != "traveling"
            or not any(v.uid == uid and v.near for v in visible_caravans(sim))):
        return ()
    return tuple(sid for sid in (train.home_uid, train.market_uid)
                 if sid in sim.state.discovered_settlements and sid in sim.state.settlements)


def catalogue(sim, town, train_uid):
    """Catalogued staples and discovered goods. Never read an unknown seller's stock."""
    from .merchant_counters import WARES
    known = set(WARES)
    known.update(crop.seed_item for crop in sim.registry.crops.values())
    known.update(sim.state.player_discovered_items)
    known.update(sim.entities.get(sim.player_id, Inventory).items)
    if train_uid:
        train = sim.state.caravans.get(train_uid)
        if train:
            known.update(train.goods)
    else:
        known.update(iid for iid,n in town.stocks.items() if n > 0)
    return sorted((i for i in known if eligible(sim.registry,i)), key=lambda i:(sim.registry.items[i].name,i))


def charge(cost):
    return cost + max(1, (cost+9)//10)


def execute(sim, cmd):
    state, minute = sim.state, sim.clock.minute
    if (cmd.actor != sim.player_id or type(cmd.quantity) is not int or type(cmd.price) is not int
            or not all(type(s) is str for s in (cmd.town_uid,cmd.train_uid,cmd.note_uid,cmd.item_id))):
        return "That freight quote is invalid."
    town = state.settlements.get(cmd.town_uid)
    if not town or "player" in state.interior_actors:
        return "The freight counter is out of reach."
    if cmd.train_uid:
        if cmd.action != "post" or town.uid not in endpoints(sim, cmd.train_uid):
            return "Speak to this leader again to place your request."
    elif not counter_here(sim,town):
        return "Move back to the market to use the freight counter."
    if cmd.action == "post":
        if (cmd.item_id not in catalogue(sim,town,cmd.train_uid)
                or cmd.price != charge(ceiling(sim.registry,cmd.item_id))):
            return "That quote changed. Ask for current terms."
        note = post(sim.economy,town,"player",cmd.item_id,cmd.quantity,minute,"trade")
        if not note:
            return "That item is already on order or the order book is full."
        return f"Request lodged at {town.name}. Check Freight at the market. Pay only on pickup."
    note = state.freight_orders.get(cmd.note_uid)
    if (not note or note.requester_uid != "player" or note.town_uid != town.uid
            or note.item_id != cmd.item_id or note.quantity != cmd.quantity):
        return "The order has changed."
    if cmd.action == "cancel" and note.status == "open":
        del state.freight_orders[note.uid]
        return "Request cancelled. No copper was charged."
    if (cmd.action != "collect" or note.status != "ready" or cmd.price != charge(note.paid)
            or minute-note.received >= LIFETIME):
        return "The parcel is unavailable. Review the freight ledger."
    inv = sim.entities.get(sim.player_id, Inventory)
    from .pack_load import trade_refusal
    if reason := trade_refusal(sim, note.item_id, note.quantity, cmd.price):
        return reason
    if not inv.remove(COIN,cmd.price):
        return "You need more copper to collect that parcel."
    town.guild_funds[note.guild] = town.guild_funds.get(note.guild,0)+cmd.price
    inv.add(note.item_id,note.quantity)
    transfer(sim.economy,note,note.uid,"player",minute,"Freight collected")
    sim.economy.record_transaction(town.uid, "freight_pickup","player",note.uid,
                                   copper_value=cmd.price, requested={note.item_id:note.quantity},minute=minute)
    del state.freight_orders[note.uid]
    return f"Collected {note.quantity} × {sim.registry.items[note.item_id].name} for {cmd.price} copper."
