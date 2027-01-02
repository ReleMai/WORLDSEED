"""Settle one common-room round. Plans contain budgets, never ownership."""
from worldseed.core.rng import hash_u64

from . import industry, meal_quality, npc_metabolism, party, stolen_goods, taverns
from .household_economy import record_work_trade
from .interiors import room_at
from .listening import speak
from .tavern_visits import serving

ALE = "core:small_ale"


def intoxication(npc, minute):
    """One unit wears off per minute of game time, including offline time."""
    for m in reversed(npc.memories):
        if m.get("type") == "tavern_ale":
            return max(0, min(180, m.get("sober", 0) - minute))
    return 0


def _bar(system, plan, town, keeper, minute):
    from .physical_goods import SettlementPhysicalGoodsSystem
    for store in taverns.stores(system.sim, plan):
        if store.profile_id != "core:inn_barrel" or stolen_goods.count(
                system.state, ALE, holder="container:" + store.uid):
            continue
        if not store.items.get(ALE) and town.stocks.get(ALE, 0) > 0:
            SettlementPhysicalGoodsSystem(system.state, system.sim.registry).stage_from_settlement(
                town, store, minute, items={ALE: 6}, source_uid=keeper.uid)
        if store.items.get(ALE):
            return store
    return None


def _supper(sim,npc,keeper,town,plan,minute):
    if npc.hunger<45:
        return False
    iid = "core:bread"
    for counter in taverns.stores(sim,plan):
        holder = "container:"+counter.uid
        if not counter.items.get(iid) or stolen_goods.count(sim.state,iid,holder=holder):
            continue
        price = sim.economy._import_price(town,iid)
        if not 0<price<=npc.wealth:
            return False
        npc.wealth -= price
        taverns.pay(sim.state,keeper,town,price,minute)
        record_work_trade(sim.state,npc,minute,"inn_supper",price,{iid:1})
        counter.items[iid] -= 1
        if not counter.items[iid]:
            del counter.items[iid]
        _serve(sim,npc,iid,minute,holder)
        return True
    return False


def _serve(sim,npc,iid,minute,holder):
    if npc.family_uid in sim.state.households:
        from .household_meals import _serve as serve_meal
        serve_meal(sim.households,npc,minute,{iid:1},"tavern",holder)
    else:
        npc_metabolism.eat(npc,sim.registry,{iid:1},minute)
        meal_quality.move(sim.state,{iid:1},holder)


def _drink(sim, npc, keeper, town, store, minute, price, buzz):
    npc.wealth -= price
    taverns.pay(sim.state, keeper, town, price, minute)
    record_work_trade(sim.state, npc, minute, "inn_drink", price, {ALE: 1})
    store.items[ALE] -= 1
    if not store.items[ALE]:
        del store.items[ALE]
    holder = "container:" + store.uid
    _serve(sim,npc,ALE,minute,holder)
    npc.rest = min(100, npc.rest + (10 if buzz >= 105 else 3))
    npc.memories.append(dict(type="tavern_ale", minute=minute, sober=minute + buzz,
                             subject=keeper.uid, salience=5, valence=2))
    del npc.memories[:-40]


def _rooms(sim, plan, town, keeper, minute, bids):
    guests = sim.state.tavern_guests
    if not bids or len(guests) >= taverns.GUEST_CAP:
        return
    # A larger budget gets first choice, but the posted rate is the same for everyone.
    rooms = sorted(taverns.guest_rooms(sim, plan, minute), key=lambda r: (r.copper, r.key))
    for bid, npc in sorted(bids, key=lambda pair: (-pair[0], pair[1].uid)):
        if not rooms or rooms[0].copper > bid or len(guests) >= taverns.GUEST_CAP:
            break
        offer = rooms.pop(0)
        guests[npc.uid] = taverns.booking(plan.building_id, offer, minute, 1)
        npc.wealth -= offer.copper
        taverns.pay(sim.state, keeper, town, offer.copper, minute)
        record_work_trade(sim.state, npc, minute, "inn_room", offer.copper, {})
        if not rooms:
            speak(sim, keeper, "Last room's taken. I'll keep the stairs lit.")


def _companions(plan, actor, other):
    if abs(actor.x-other.x) + abs(actor.y-other.y) > 6500:
        return False
    room = room_at(plan, actor.x, actor.y)
    return room and room is room_at(plan, other.x, other.y)


def _pair(sim, minute, a, b, stake):
    for npc, partner in ((a, b), (b, a)):
        rel = npc.relationships.setdefault(partner.uid, {"fear": 0, "respect": 0, "obligation": 0})
        for key, delta in (("familiarity", 2), ("trust", 1), ("affection", 1)):
            rel[key] = min(100, rel.get(key, 0) + delta)
        npc.memories.append(dict(minute=minute, type="social", subject=partner.uid, salience=5, valence=5))
        del npc.memories[:-40]
    if not stake:
        speak(sim, a, "To good company!" if intoxication(a, minute) else "How was your day?")
        return
    rolls = [1 + hash_u64(sim.seed, "inn-dice", n.uid, minute//30) % 6 for n in (a, b)]
    if rolls[0] == rolls[1]:
        speak(sim, b, f"Two {rolls[0]}s! Take your copper back.")
        return
    winner, loser = (a, b) if rolls[0] > rolls[1] else (b, a)
    winner.wealth += stake
    loser.wealth -= stake
    record_work_trade(sim.state, winner, minute, "dice_winnings", stake, {})
    record_work_trade(sim.state, loser, minute, "dice_losses", stake, {})
    speak(sim, winner, f"{max(rolls)} beats {min(rolls)}! That's {stake} copper.", emoji="coin")


def _decisions(sim, plan, people, minute, price, stock):
    rows = []
    for npc, actor in people:
        home = sim.state.interiors.get("interior:" + npc.home_id)
        walk = (abs(plan.exterior_x - home.exterior_x) + abs(plan.exterior_y - home.exterior_y)
                if home else 35 if npc.home_id else 100)
        family = sim.state.households.get(npc.family_uid)
        social = npc.needs.get("social", 0)
        cash = 0 if family and family.food_shortage else max(0, min(1000000, npc.wealth - 5))
        buzz = intoxication(npc, minute)
        quote = price if stock and cash >= price and buzz < 105 else 0
        if quote:
            stock -= 1
        friends = sum(1 for _, other in people if other is not actor and _companions(plan, actor, other))
        roll = hash_u64(sim.seed, "inn-round", npc.uid, minute//30) % 100
        rows.extend((cash, social, npc.rest, min(255, walk), buzz, quote, min(24, friends), roll, minute//60%24))
    planner = getattr(getattr(sim.economy, "industry", None), "tavern", industry.tavern)
    return planner(len(people), rows)


def play(system, plan, town, minute):
    """A single actor triggers all due seats. Advancing each task prevents duplicate spending."""
    sim, state = system.sim, system.state
    people = []
    keeper = None
    for uid, actor in system.actors_in_space(plan.uid):
        npc = state.npcs.get(uid)
        if not npc or not npc.alive or npc.age < 18:
            continue
        if serving(npc, plan, sim.seed, minute):
            keeper = npc
        task = npc.tasks[0] if npc.tasks else {}
        if (task.get("action") != "tavern" or task.get("visit_property") != plan.building_id
                or task.get("next_round", minute+1) > minute):
            continue
        task["next_round"] = (minute//30 + 1)*30
        if (npc.hp > 50 and minute < task["closing"] and not actor.waypoints
                and (actor.x, actor.y) == (actor.target_x, actor.target_y)
                and npc.thirst < 85 and npc.hunger < 85 and not sim.npcs.speaking(npc)
                and not party.reserved(state, uid, minute)):
            people.append((npc, actor))
    if not people or not keeper:
        return
    store = _bar(system, plan, town, keeper, minute)
    price = sim.economy._import_price(town, ALE) if store else 0
    if price > 100:
        price = 0
    decisions = _decisions(sim, plan, people, minute, price, store.items.get(ALE, 0) if store else 0)
    bids, pairs = [], []
    for index, (npc, actor) in enumerate(people):
        buy, buzz, bid, stake, relief = decisions[5*index:5*index+5]
        if buy:
            _drink(sim, npc, keeper, town, store, minute, price, buzz)
        if bid and npc.uid not in state.tavern_guests:
            bids.append((bid, npc))
        npc.needs["social"] = max(0, npc.needs.get("social", 0) - relief)
        actor.action = "drinking ale" if buy else "socializing" if relief else "at the inn"
        if not buy and not bid and not stake and _supper(sim,npc,keeper,town,plan,minute):
            actor.action = "eating"
        if buzz:
            actor.action += " (drunk)" if buzz >= 105 else " (tipsy)"
        pairs.append((npc, actor, stake))
    _rooms(sim, plan, town, keeper, minute, bids)
    # Match willing gamblers first, then choose the nearest conversation partner.
    pairs.sort(key=lambda p: not p[2])
    while pairs:
        npc, actor, stake = pairs.pop(0)
        choices = [(not bool(wager), abs(actor.x-a.x) + abs(actor.y-a.y), i)
                   for i, (_, a, wager) in enumerate(pairs) if _companions(plan, actor, a)]
        if choices:
            other, partner, wager = pairs.pop(min(choices)[2])
            if min(stake, wager):
                for guest in (actor, partner):
                    _, sep, status = guest.action.partition(" (")
                    guest.action = "playing dice" + sep + status
            _pair(sim, minute, npc, other, min(stake, wager))
