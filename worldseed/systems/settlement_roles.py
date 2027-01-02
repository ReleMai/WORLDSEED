"""Place newly generated representatives in the trades their town can support."""
from collections import defaultdict

from worldseed.systems.professions import SettlementProfessionSystem
from worldseed.systems.settlement_population import SettlementPopulationBinder
from worldseed.systems.workshops import STATION_PIECE_ALIASES


def _work_opportunities(town, skeleton, registry):
    """Prioritize local extraction and workshops with real inputs on hand.

    This is an initial occupation preference only. Daily labor, purchasing and
    fixture reservations still have to succeed before any goods can be made.
    """
    live = {s.uid: s.function for s in skeleton.structures if not s.destroyed}
    functions = set(live.values())
    trades = SettlementPopulationBinder.WORK_FUNCTIONS
    stations = defaultdict(set)
    carving_hut = False
    for piece in skeleton.pieces:
        definition = registry.settlement_pieces.get(piece.piece_id)
        if (live.get(piece.structure_plan_id) == 'logging_camp'
                and 'hand_carving' in getattr(definition, 'tags', ())):
            carving_hut = True
        station = STATION_PIECE_ALIASES.get(piece.piece_id)
        if not station:
            continue
        role = getattr(definition, 'workplace_role', '')
        if live.get(piece.structure_plan_id) in trades.get(role, ()):
            stations[role].add(station)

    priority = []
    if ('farming' in town.resource_specializations and 'barn' in functions
            and any(p.kind == 'farm' for p in skeleton.parcels)):
        priority.append('farmer')
    for industry, site, role in (('logging','logging_camp','lumberjack'), ('mining','mine_site','miner')):
        if industry in town.resource_specializations and site in functions:
            priority.append(role)
    # A built-in coal bin in the smith's yard is the actual stack. Staff one
    # only when the plan provides both a consumer and a place to burn wood.
    if any(piece.piece_id == "core:coal_bin_piece" and live.get(piece.structure_plan_id) == "smithy"
           for piece in skeleton.pieces):
        priority.extend(("smith", "coal_man"))

    supplied = set()
    for proc in registry.settlement_processes.values():
        if proc.occupation not in stations or (proc.knowledge and proc.knowledge not in town.knowledge):
            continue
        recipe = registry.recipes.get(proc.recipe_id)
        station = proc.station or (recipe.station if recipe else None)
        if not proc.inputs or (station and station not in stations[proc.occupation]):
            continue
        if not station and proc.id not in SettlementProfessionSystem.PROCESS_IDS.get(proc.occupation, ()):
            continue
        if all(town.stocks.get(iid, 0) >= count for iid, count in proc.inputs.items()):
            supplied.add(proc.occupation)
    # A logging town can provision its own joiner once the first timber arrives.
    if 'lumberjack' in priority and ('carpenter' in stations or carving_hut):
        priority.append('carpenter')
    priority.extend(sorted(supplied - set(priority)))
    priority.extend(sorted(set(stations) - set(priority)))
    return priority, functions


def staff_new_settlement(town, skeleton, residents, registry):
    """Fill gaps once, before anyone has a home, tools, history or a shift."""
    if skeleton is None:
        return
    opportunities, functions = _work_opportunities(town, skeleton, registry)
    roles = SettlementPopulationBinder.WORK_FUNCTIONS
    seen = set()
    displaced, duplicate = [], []
    for npc in sorted(residents, key=lambda n: n.uid):
        if npc.age < 16 or not npc.alive or npc.settlement_id != town.uid:
            continue
        if not functions.intersection(roles.get(npc.occupation, ())):
            displaced.append(npc)
        elif npc.occupation in seen:
            duplicate.append(npc)
        seen.add(npc.occupation)
    missing = (role for role in opportunities if role not in seen)
    for npc, role in zip(displaced + duplicate, missing):
        npc.occupation = role


def staff_local_vacancies(town, skeleton, residents, newcomers, registry, seed):
    """Allocate only new adults. Existing shifts, trades and leases stand."""
    from worldseed.systems.npc_schedule import daily_schedule

    roles, functions = _work_opportunities(town, skeleton, registry)
    local = SettlementPopulationBinder.WORK_FUNCTIONS
    preferred = [role for role in ("herder", "merchant", "cook", *roles, *local)
                 if functions.intersection(local.get(role, ())) and (role != "coal_man" or role in roles)]
    taken = {n.occupation for n in residents if n.alive and n.age >= 16}
    free = list(newcomers)
    for role in preferred:
        if free and role not in taken and role != "guard":
            free.pop(0).occupation = role
            taken.add(role)

    # A watchhouse has three shifts, not three guards on the same watch.
    if "watchhouse" in functions:
        def shift(npc):
            return next(b.start_minute for b in daily_schedule(npc, seed) if b.activity == "guard")
        staffed = {shift(n) for n in residents if n.alive and n.age >= 16 and n.occupation == "guard"}
        for npc in list(free):
            original = npc.occupation
            npc.occupation = "guard"
            hour = shift(npc)
            if hour not in staffed:
                staffed.add(hour)
                free.remove(npc)
            else:
                npc.occupation = original

    if getattr(getattr(skeleton, 'plan', None), 'version', 0) >= 18:
        booths = sum(s.function == "market" and not s.destroyed for s in skeleton.structures)
        staffed = sum(n.occupation == 'merchant' and n.alive and n.age >= 16
                      for n in (*residents, *newcomers))
        for n in free:
            if staffed >= booths:
                break
            if n.occupation != "merchant" and (n.occupation == 'guard'
                    or not functions.intersection(local.get(n.occupation, ()))):
                n.occupation = "merchant"
                staffed += 1

    # Extra hands can seek market work, study or meet others. They cannot
    # each claim an imaginary second copy of a single workshop fixture.
    for npc in free:
        if npc.occupation == "guard" or not functions.intersection(local.get(npc.occupation, ())):
            npc.occupation = "unemployed"
