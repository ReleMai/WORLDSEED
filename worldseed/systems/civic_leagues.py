"""Founding endowments and the competition for a city's limited workforce."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from worldseed.core.rng import hash_u64
from worldseed.systems.npc_schedule import daily_schedule

# The four leagues have no independent population or inventories. Membership
# follows a resident's current trade and each council allocates existing hands.
LEAGUES = {
    "watch": ("Gate Wardens", ("guard",)),
    "craft": ("Fellowship of the Hammer", ("smith", "carpenter", "mason", "weaver", "potter")),
    "trade": ("Carters' Exchange", ("merchant", "miller", "baker", "brewer")),
    "commons": ("Granary Circle", ("farmer", "herder", "fisher", "hunter")),
}
EXPORTS = {
    "mining": ("iron_ore", "coal", "stone"),
    "farming": ("wheat", "turnip", "fiber"),
    "logging": ("wood", "bark", "fiber"),
    "livestock": ("hide", "meat", "wheat"),
    "fishing": ("largemouth_bass", "smoked_fish", "fiber"),
}


def seat_priority(plan):
    """Use productive land, access, defensibility and then stable coordinates."""
    score = plan.settlement_score if hasattr(plan, "settlement_score") else plan.score
    return (3 * score + 2 * plan.route_value + plan.carrying_capacity
            + plan.defensibility // 2 + plan.crossing_value // 2,
            score, -plan.region_y, -plan.region_x)


def founding_size(seed, plan, capital):
    score = plan.settlement_score if hasattr(plan, "settlement_score") else plan.score
    capacity = (plan.carrying_capacity * 2 + score + plan.route_value) // 4
    # Older hamlets and recently founded settlements can occupy similar land.
    maturity = hash_u64(seed, "market-maturity", plan.region_x, plan.region_y) % 100
    prosperity = min(100, (capacity * 2 + maturity * 3 + plan.route_value) // 6)
    if capital:
        return min(600, 300 + capacity * 2 + maturity), min(100, 65 + prosperity // 3)
    return min(175, 14 + capacity // 12 + maturity * maturity * (70 + capacity) // 10000), prosperity


def founding_scale(capital, version):
    return (2 if capital else 3) if version >= 21 else 1


def endow(town, plan, faction, seed, specialties, *, version=0):
    """Initial conditions only. Never called for an existing market."""
    town.is_capital = (faction.seat_region == f"{town.region_x},{town.region_y}"
                       and faction.prominence >= 65)
    population, prosperity = founding_size(seed, plan, town.is_capital)
    # Keep the charter rank selected by the terrain-first startup survey.
    # The expanded survey supports three households per rural founding share
    # and two in a capital. Scale starter supplies with those households.
    scale = founding_scale(town.is_capital, version)
    population *= scale
    town.population = town.founding_population = population
    town.founding_prosperity = prosperity
    town.wealth = population * (9 + prosperity // 3 + (30 if town.is_capital else 0))
    town.resource_specializations = list(specialties)
    stocks = town.stocks
    if scale > 1:
        for item in stocks:
            stocks[item] *= scale
    for iid, quantity in list(stocks.items()):
        if not iid.endswith("_seed"):
            stocks[iid] = max(int(quantity > 0), quantity * min(100, 22 + population) // 100)
    if town.is_capital:
        town.knowledge.extend(["tech:smelting", "tech:steelmaking", "knowledge:literacy"])
        town.council = {key: 25 for key in LEAGUES}
        # Feeding the capital relies on continuous imports once stores run low.
        for item, count in (("bread", population), ("smoked_fish", population // 2),
                            ("flour", 90), ("iron_bloom", 18), ("fiber", 24),
                            ("iron_pick", 14), ("iron_sword", 24), ("steel_pick", 8),
                            ("woven_cloth", 36), ("clay_pot", 26), ("soap", 40),
                            ("wood_round_shield", 18), ("leather_hood", 18)):
            stocks["core:" + item] = count
    else:
        if prosperity >= 60:
            town.knowledge.append("tech:smelting")
        for kind in specialties:
            for i, name in enumerate(EXPORTS.get(kind, ())):
                iid = "core:" + name
                stocks[iid] = stocks.get(iid, 0) + (70 + prosperity + population // 3) // (i + 1)


def council_session(state, town):
    """Rebalance influence at the monthly meeting. Seats always sum to 100."""
    if not town.is_capital:
        return
    faction = state.factions.get(town.faction_id)
    seats = {key: 12 + town.council.get(key, 25) // 2 for key in LEAGUES}
    for n in state.npcs.values():
        if n.settlement_id == town.uid and n.alive and n.age >= 16:
            for key, (_, trades) in LEAGUES.items():
                if n.occupation in trades:
                    seats[key] += 1 + min(3, max(0, n.wealth) // 120)
    seats["watch"] += town.border_pressure // 3 + (38 if faction and faction.at_war else 0)
    seats["trade"] += town.route_centrality // 4 + min(24, town.market_load)
    seats["craft"] += min(25, town.stocks.get("core:iron_ore", 0) + town.stocks.get("core:iron_bloom", 0))
    seats["commons"] += town.food_stress
    total = sum(seats.values())
    elected = {k: v * 100 // total for k, v in seats.items()}
    for key in sorted(seats, key=lambda k: -(seats[k] * 100 % total))[:100 - sum(elected.values())]:
        elected[key] += 1
    town.council = elected


def allocate_civic_labor(town, pool):
    """Transfer labor before reservations. No second production or pay pass."""
    if not getattr(town, "founding_population", 0):
        return

    def transfer(role, requested, sources):
        for source in sources:
            if role == source:
                continue
            # Leave a local hiring pool for household moves and market shifts.
            floor = max(1, workers // 50) if source == "general" else 1
            moved = min(max(0, requested), max(0, pool.get(source, 0) - floor))
            pool[source] = pool.get(source, 0) - moved
            pool[role] = pool.get(role, 0) + moved
            requested -= moved
            if requested <= 0:
                break

    workers = sum(pool.values())
    if town.is_capital:
        # City households buy raw materials instead of running their own mines.
        transfer("guard", workers // 19, ("general", "hunter", "miner"))
        budget = workers // 9
        for key, influence in sorted(town.council.items(), key=lambda e: -e[1]):
            role = LEAGUES[key][1][0]
            transfer(role, budget * influence // 100,
                     ("general", "miner", "lumberjack", "hunter", "fisher", "herder"))
    else:
        roles = {"farming":"farmer", "logging":"lumberjack", "mining":"miner",
                 "livestock":"herder", "fishing":"fisher"}
        for specialty in town.resource_specializations[:2]:
            if specialty in roles:
                transfer(roles[specialty], max(1, workers // 12),
                         ("general", "scholar", "brewer", "hunter", "potter", "weaver"))
        if town.founding_prosperity >= 60:
            transfer("guard", workers // 22, ("general", "hunter"))


# Wear intervals for public tools only. A named worker's carried equipment
# has already left the settlement market and cannot be counted here.
IMPLEMENTS = {
    "miner": (("core:steel_pick", 18, 50), ("core:iron_pick", 11, 30)),
    "lumberjack": (("core:stone_axe", 6, 35),),
    "guard": (("core:iron_sword", 28, 0), ("core:wood_round_shield", 14, 0)),
}


def equipment_bonus(town, proc):
    # Crafting and detached market projections have no charter workforce.
    if proc.inputs or proc.recipe_id or not getattr(town, "founding_population", 0):
        return 0
    for iid, _, bonus in IMPLEMENTS.get(proc.occupation, ()):
        if town.stocks.get(iid, 0):
            return bonus
    return 0


def use_tools(town, day, seed, used):
    if not getattr(town, "founding_population", 0):
        return
    for role, tools in IMPLEMENTS.items():
        workers = town.labor_pool.get(role, 0)
        if not workers:
            continue
        for iid, interval, _ in tools:
            if iid in used or not town.stocks.get(iid, 0):
                continue
            if day % interval == hash_u64(seed, "tool-wear", town.uid, iid) % interval:
                used[iid] = min(town.stocks[iid], max(1, workers // 10))
                town.stocks[iid] -= used[iid]
            if role != "guard":
                break


def staff_watch(town, residents, recruits, seed):
    """Use the first appointment only. Killed and emigrated guards aren't refilled."""
    if not town.founding_population:
        return
    desired = (min(22, town.founding_population // 23) if town.is_capital
               else min(7, town.founding_population * town.founding_prosperity // 1800))
    # Prioritize a trader and balance watch shifts across existing adults.
    people = [n for n in (*residents, *recruits) if n.alive and n.age >= 16]
    counts = Counter(p.occupation for p in people)
    free = [n for n in recruits if n.age >= 16 and n.alive and n.occupation not in ("guard", "merchant")]

    def priority(npc):
        # Keep specialists when another adult can take the post.
        return npc.occupation != "unemployed", counts[npc.occupation] <= 1

    if not counts["merchant"] and free:
        trader = min(free, key=lambda n: (priority(n), n.uid))
        free.remove(trader)
        counts[trader.occupation] -= 1
        trader.occupation = "merchant"

    def shift(npc):
        guard = npc if npc.occupation == "guard" else replace(npc, occupation="guard")
        return next(b.start_minute for b in daily_schedule(guard, seed) if b.activity == "guard")

    staffed = Counter(shift(n) for n in people if n.occupation == "guard")
    shifts = {n.uid: shift(n) for n in free}
    for _ in range(min(len(free), desired - counts["guard"])):
        selected = min(free, key=lambda n: (priority(n), staffed[shifts[n.uid]], n.uid))
        free.remove(selected)
        counts[selected.occupation] -= 1
        selected.occupation = "guard"
        staffed[shifts[selected.uid]] += 1
