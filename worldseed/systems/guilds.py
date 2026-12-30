"""Commercial chapters use existing civic leagues, people, purses and property."""
from collections import Counter, defaultdict

from worldseed.core.rng import hash_u64
from .careers import trade_key
from .civic_leagues import LEAGUES
from .regional_markets import CHARTER


CHAPTERS = {job: key for key, (_, jobs) in LEAGUES.items() for job in jobs if key != "watch"}
CHAPTERS.update(miner="craft", lumberjack="craft", tanner="craft", cook="trade")


def guild_title(npc):
    key = CHAPTERS.get(npc.occupation)
    return LEAGUES[key][0] if key and npc.age >= 16 else ""


def guild_lines(state, town):
    """Numbers for visited town ledgers and local dialogue. Never reveal personal names."""
    lines = []
    if town.food_stress >= 60:
        lines.append("Famine. Grain buyers seek emergency deliveries on open roads.")
    merchants = [n for n in state.npcs.values() if n.settlement_id == town.uid
                 and n.occupation == "merchant" and n.alive and n.age >= 16 and not n.migration_uid]
    if merchants:
        owners = sum(town.property_owners.get(n.workplace_id) == n.uid for n in merchants)
        lines.append(f"{LEAGUES['trade'][0]} · {len(merchants)} merchants, {owners} own their premises")
    makers = sum(town.labor_pool.get(job, 0) for job, key in CHAPTERS.items() if key == "craft")
    if makers:
        lines.append(f"{LEAGUES['craft'][0]} · {makers} craft hands")
    return lines


def appoint_founders(town, people, seed):
    """Skill at first promotion depends on experience and access to specialist training."""
    if not town.founding_population:
        return
    for npc in people:
        if not npc.alive or npc.age < 16 or npc.occupation not in CHAPTERS:
            continue
        key = trade_key(npc.occupation)
        if not key or key in npc.skills:
            continue
        roll = hash_u64(seed, "guild-training", town.uid, npc.uid, key) % 100
        mastery = 1 + int(town.founding_prosperity >= 70) + 12*int(town.is_capital)
        if npc.age >= 35 and roll < mastery:
            rank = 9
        else:
            rank = min(8, 1 + max(0, npc.age-16)//14 + roll%3 + 2*int(town.is_capital))
        npc.skills[key] = rank


def place_merchants(town, people, structures):
    """Choose actual trading sites once. Existing assignments survive reactivation."""
    sites = [s for s in structures if not s.destroyed and s.function == "market"]
    load = Counter(n.workplace_id for n in people if n.occupation == "merchant")
    for n in sorted(people, key=lambda person: (-person.wealth, person.uid)):
        if not sites or n.occupation != "merchant" or n.workplace_id or n.age < 16:
            continue
        # Prefer owned sites, spread operators, then match wealth to rent.
        site = min(sites, key=lambda s: (town.property_owners.get(s.uid) != n.uid,
                                         load[s.uid], bool(s.enclosed) != (n.wealth >= 180), s.uid))
        n.workplace_id = site.uid
        load[site.uid] += 1


def buy_premises(state, town, site, price):
    """First sale only. Keep working capital for stock and the next day's food."""
    if town.food_stress >= 40:
        return town.uid
    candidates = (n for n in state.npcs.values() if n.alive and n.age >= 18 and not n.migration_uid
                  and n.occupation == "merchant" and n.settlement_id == town.uid
                  and n.workplace_id == site and n.wealth >= price + max(20, price//3))
    buyer = max(candidates, key=lambda n: (n.wealth, n.uid), default=None)
    if not buyer:
        return town.uid
    from .household_economy import record_work_trade
    buyer.wealth -= price
    town.wealth += price
    record_work_trade(state, buyer, state.clock_minute, "shop_title", price, {})
    return buyer.uid


def charter_sponsors(economy, minute):
    """One bid per eligible merchant. Never reserve a second copy of the sponsor's purse."""
    state = economy.state
    groups = defaultdict(list)
    for n in state.npcs.values():
        if (n.occupation == "merchant" and n.alive and n.age >= 16 and not n.migration_uid
                and n.settlement_id in state.settlements and n.wealth >= 15):
            groups[n.settlement_id].append(n)
    awards = {sid: members[0] for sid, members in groups.items() if len(members) == 1}
    rivals = [n for members in groups.values() if len(members) > 1 for n in members]
    if not rivals:
        return awards
    recent = Counter(c.sponsor_uid for c in state.caravans.values()
                     if c.leader and not c.leg_index and 0 <= minute - c.depart_minute < 5*1440)
    bids = []
    for n in rivals:
        town = state.settlements[n.settlement_id]
        family = state.households.get(n.family_uid)
        strain = max(0, family.hardship_score) if family else 0
        influence = town.council.get("trade", 0) if town.property_owners.get(n.workplace_id) == n.uid else 0
        bids.append((min(240, n.wealth), min(10, max(0, n.skills.get("trading", 0))),
                     influence, recent[n.uid], strain))
    results = economy.regional_calculation(CHARTER, bids)
    best = {}
    for n, score in zip(rivals, results):
        key = (score, n.wealth, n.uid)
        if key > best.get(n.settlement_id, ()):
            best[n.settlement_id] = key
            awards[n.settlement_id] = n
    return awards
