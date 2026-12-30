"""Read-only notices from active markets and people the player can reach."""
from __future__ import annotations

from collections import Counter

from worldseed.core.rng import hash_u64
from worldseed.entities.components import Inventory
from worldseed.systems.commission_state import ACTIVE_LIMIT, DEADLINE, Commission
from worldseed.systems.knowledge import OCCUPATION_KNOWLEDGE, PREREQUISITES
from worldseed.systems.place_knowledge import willing


def board_location(sim):
    """Closest visited, active board and distance, using the real market frontage."""
    if sim.player_pos.z or sim.interiors.player_presence() is not None:
        return None
    choices = []
    for uid in sim.settlement_physicalization.active_settlement_ids:
        town = sim.state.settlements.get(uid)
        if not town or uid not in sim.state.visited_settlements or town.population <= 0:
            continue
        point = sim.settlement_physicalization.board_points.get(uid)
        if point is None:
            continue
        distance = abs(sim.player_pos.x - point.x) + abs(sim.player_pos.y - point.y)
        choices.append((distance, uid, point))
    if not choices:
        return None
    distance, uid, point = min(choices)
    return sim.state.settlements[uid], point, distance


def issuer(sim, npc_uid):
    if npc_uid:
        if npc_uid not in sim.state.introduced_npcs or npc_uid not in sim.state.discovered_npcs:
            return None
        return sim._conversation_target(npc_uid, notify=False)
    nearest = board_location(sim)
    return nearest[0] if nearest and nearest[2] <= 2 else None


def _personal_demand(sim, npc, town):
    """Named workers request missing inputs for their own trade or a meal."""
    owned = Counter(npc.inventory)
    for store in sim.npc_storage.own_storages(npc, town):
        owned.update(store.items)
    needs = {}
    if npc.workplace_id:
        from .workplace_hiring import supervisor
        from .npc_equipment import JOB_TOOLS
        tools = JOB_TOOLS.get(npc.occupation, ())
        if tools and not any(owned[t] for t in tools) and (board := supervisor(sim, npc)):
            for tool in tools:
                if tool in sim.registry.items:
                    needs[tool] = (90, 1, f"I need a tool to keep the {board.title.lower()} working.")
    for process in sim.registry.settlement_processes.values():
        if process.occupation != npc.occupation:
            continue
        if process.knowledge and process.knowledge not in town.knowledge:
            continue
        if town.stocks.get(process.priority_good, 0) >= sim.economy.targets.get(process.priority_good, 30):
            continue
        for item, required in process.inputs.items():
            deficit = required - owned[item]
            if deficit <= 0:
                continue
            score = 150 if npc.assigned_process_id == process.id else 45
            if town.stocks.get(item, 0) < deficit:
                score += 35
            product = sim.registry.items[process.priority_good].name
            reason = f"I need supplies to make {product.lower()}."
            needs[item] = max(needs.get(item, (0, 0, "")), (score, deficit, reason))
    if npc.hunger >= 35 and not any(owned[item] > 0 for item in sim.economy.foods):
        for item in sim.economy.foods:
            if item in sim.registry.items and sim.registry.items[item].nutrition > 0:
                needs[item] = (npc.hunger + 40, 1, "My pantry is bare. I could use something to eat.")
    return needs


def _market_demand(sim, town):
    needs = {}
    for item, target in sim.economy.targets.items():
        stock = town.stocks.get(item, 0)
        if target > stock and item in sim.registry.items:
            deficit = target - stock
            reason = f"The market has {stock} in stock against a target of {target}."
            needs[item] = (100 * deficit // target, deficit, reason)
    return needs


def _methods(sim, needs):
    raw = {item for source in sim.registry.resources.values()
           if "natural_container" not in source.tags for item in source.yields}
    surface = raw.copy()
    raw.update(t.gather_item for t in sim.registry.terrains.values()
               if t.gather_item and t.gather_amount > 0 and t.depleted_to and "underground" in t.tags)
    methods = {item: ("gather", "", 15 if item in surface else 0) for item in raw}
    learned = set(sim.state.player_discovered_recipes)
    inv = sim.entities.get(sim.player_id, Inventory)
    recipes = {}
    for recipe in sim.registry.recipes.values():
        eligible = [item for item in recipe.outputs if item in needs and item not in raw and item not in recipe.inputs]
        if not eligible:
            continue
        if recipe.knowledge and recipe.knowledge not in sim.state.player_knowledge:
            continue
        known = recipe.id in learned or not sim.state.player_crafting_discovery_enabled
        # Unlearned, simple jobs include a workshop lead after acceptance.
        # Never ask for an undiscoverable or locked technique.
        if not known and not 1 <= len(sim.crafting.discovery_signature(recipe)) <= 5:
            continue
        # Prefer work this player already has materials for, including
        # specialized commissions that require a return trip to a station.
        supplied = sim.crafting.resolve_inputs(recipe, inv) is not None
        rank = (not known, not supplied, bool(recipe.station), recipe.difficulty, recipe.minutes, recipe.id)
        for item in eligible:
            if item not in recipes or rank < recipes[item]:
                recipes[item] = rank
    for item, (unknown, missing, station, difficulty, _, recipe) in recipes.items():
        simple = 20 if not station else 0
        if not missing:
            simple += 45
        if set(sim.registry.recipes[recipe].inputs) <= surface:
            simple += 20
        methods[item] = ("craft", recipe, (0 if unknown else 50) + simple - difficulty)
    return methods


def _lesson(sim, town, npc):
    """A proven technique held by a real sponsor can become a reward."""
    known = set(sim.state.player_knowledge)
    source = set(npc.knowledge if npc else town.knowledge)
    if npc:
        process = sim.registry.settlement_processes.get(npc.assigned_process_id)
        if process and process.occupation == npc.occupation and process.knowledge in town.knowledge:
            source.add(process.knowledge)
    practical = {recipe.knowledge for recipe in sim.registry.recipes.values() if recipe.knowledge}
    trades = {fact for facts in OCCUPATION_KNOWLEDGE.values() for fact in facts}
    eligible = {fact for fact in source - known if PREREQUISITES.get(fact, set()) <= known}
    return min(eligible & practical, default="") or min(eligible & trades, default="")


def standing_bonus(score):
    return max(0, min(3, score // 6))


def offers(sim, npc_uid="", *, at_board=False):
    """Quote current needs. Acceptance recomputes the entire quote by ID."""
    state = sim.state
    owner = issuer(sim, npc_uid)
    if not owner and npc_uid and at_board:
        from .workplace_hiring import reachable_foreman
        owner = reachable_foreman(sim, npc_uid)
    if not owner:
        return ()
    npc = owner if npc_uid else None
    if npc:
        from .language import barrier
        if barrier(state,npc,"jobs"):
            return ()
    town = state.settlements.get(npc.settlement_id) if npc else owner
    if not town or town.population < 1 or (npc and (npc.age < 16 or not willing(state, npc))):
        return ()
    now = sim.clock.minute
    active = {job.item for job in state.player_commissions.values() if job.status == "active"}
    if len(active) >= ACTIVE_LIMIT:
        return ()
    unavailable = active | {job.item for job in state.player_commissions.values()
                            if job.town == town.uid and job.npc == npc_uid and job.closed // 1440 == now // 1440}
    needs = _personal_demand(sim, npc, town) if npc else _market_demand(sim, town)
    methods = _methods(sim, needs)
    lesson = _lesson(sim, town, npc)
    faction = town.faction_id if not npc and town.faction_id in state.factions else ""
    standing = (npc.relationships.get("player", {}).get("trust", 0) if npc
                else state.player_faction_reputation.get(faction, 0))
    # Preserve a portion of the payer's cash for other purchases and wages.
    budget = owner.wealth * (2 if npc else 1) // (3 if npc else 4)
    by_kind = {"gather": [], "craft": []}
    for item, (score, missing, reason) in needs.items():
        if item in unavailable or item not in methods or item == "core:copper_coin":
            continue
        kind, recipe, priority = methods[item]
        unit = sim.economy.trade_price(town.uid, item, False)
        unit += 1 + standing_bonus(standing)
        quantity = min(missing, budget // unit, 4 if kind == "gather" else 2)
        if npc:
            quantity = min(quantity, sim.physical_goods.carry_fit(npc, item))
        if quantity < 1:
            continue
        copper = quantity * unit
        signature = hash_u64(sim.seed, "commissions.offer.v1", now // 1440, town.uid, npc_uid,
                             faction, item, recipe, quantity, copper, lesson)
        row = Commission(f"core:commission:{signature:016x}", town.uid, npc_uid, faction, owner.name,
                         kind, item, recipe, quantity, copper, reason, lesson, now, now + DEADLINE[kind])
        by_kind[kind].append((-(score + priority), signature, row))
    limit = 1 if npc else 2
    return tuple(row for group in by_kind.values() for _, _, row in sorted(group)[:limit])
