"""Workplace notices project actual crew reservations and staffed premises."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from . import careers, party
from .employment import available, priority
from .household_economy import DAILY_WAGE
from .settlement_population import SettlementPopulationBinder
from .workshops import STATION_PIECE_ALIASES
from .state import pos_key

BOARD_FUNCTIONS = frozenset(f for choices in SettlementPopulationBinder.WORK_FUNCTIONS.values()
                            for f in choices) - {"residence", "farm_field"}


def posted(state, site):
    if not site or site.function not in BOARD_FUNCTIONS or site.destroyed or site.condition <= 20:
        return False
    prop = state.properties.get(site.uid)
    return bool(prop and prop.condition > 20)


def nearby_sites(sim):
    """The notice is pinned to a visible entrance or an open work surface."""
    physical = getattr(sim, "settlement_physicalization", None)
    p = sim.player_pos
    visible = getattr(sim, "visible_tiles_set", ())
    if not physical or not visible or p.z or sim.interiors.player_presence():
        return {}
    sites = {}
    for dy in range(-2, 3):
        for dx in range(-2 + abs(dy), 3 - abs(dy)):
            tile = p.moved(dx, dy)
            if pos_key(tile.x, tile.y, 0) not in visible:
                continue
            cell = physical.cell_at(tile)
            if cell and cell.structure_id:
                site = physical.structure_by_id(cell.structure_id)
                if posted(sim.state, site) and (not site.enclosed or site.entrance == (tile.x, tile.y)):
                    sites[site.uid] = site
    return sites


def board_for(sim, uid):
    prop = sim.state.properties.get(uid)
    town = sim.state.settlements.get(prop.settlement_id) if prop else None
    if town and town.population > 0:
        return notices(sim.npcs, town, sim.clock.minute).get(uid)


def supervisor(sim, npc):
    if npc.workplace_id:
        board = board_for(sim, npc.workplace_id)
        if board and board.foreman is npc:
            return board


def reachable_foreman(sim, uid):
    npc = sim.state.npcs.get(uid)
    if (npc and uid in sim.state.introduced_npcs and uid in sim.state.discovered_npcs
            and npc.workplace_id in nearby_sites(sim) and supervisor(sim, npc)):
        return npc


@dataclass
class Board:
    site: object
    staff: list = field(default_factory=list)
    openings: list = field(default_factory=list)

    @property
    def foreman(self):
        def seniority(n):
            skill = n.skills.get(careers.trade_key(n.occupation), 0)
            return (-skill, -n.age, n.uid)
        return min((n for n in self.staff if n.hp > 40 and not n.employment),
                   key=seniority, default=None)

    @property
    def title(self):
        return self.site.function.replace("_", " ").title()


def eligible(state, npc, minute):
    return (npc.occupation == "unemployed" and not npc.workplace_id and available(npc)
            and not party.reserved(state, npc.uid, minute)
            and not any(t.get("reservation_uid") or t.get("shipment_uid") or t.get("delivery_uid")
                        for t in npc.tasks))


def _boards(economy, town, plan, people, rows, filled, private):
    """Distribute each open public crew seat to at most one local address."""
    roles = SettlementPopulationBinder.WORK_FUNCTIONS
    boards = {}
    capacity = {}
    for site in plan.structures:
        prop = economy.state.properties.get(site.uid)
        if posted(economy.state, site) and prop.settlement_id == town.uid:
            boards[site.uid] = Board(site)
            capacity[site.uid] = prop.capacity
    for n in people:
        if n.workplace_id in boards and n.age >= 16 and n.alive and not n.migration_uid:
            boards[n.workplace_id].staff.append(n)
            capacity[n.workplace_id] -= 1
        if n.employment and n.employment["site"] in boards:
            capacity[n.employment["site"]] -= 1
    if town.wealth <= 0 or not boards or not rows:
        return boards
    stations = defaultdict(set)
    for piece in plan.pieces:
        if piece.structure_plan_id in boards:
            stations[piece.structure_plan_id].add(STATION_PIECE_ALIASES.get(piece.piece_id))
    budget = town.wealth
    seeded = {crop.harvest_item for crop in economy.registry.crops.values()
              if town.stocks.get(crop.seed_item, 0) > 0}
    # Keep the sawyers' seats at the logging camp and field hands at the
    # barn ahead of secondary duties that can use several different sites.
    def rank(row):
        proc = economy.registry.settlement_processes[row.process_id]
        primary = (row.occupation in {"miner", "lumberjack"} or
                   proc.id.startswith("core:field_") and proc.priority_good in seeded)
        return (not (town.food_stress > 45 and row.occupation in {"farmer", "fisher", "hunter"}),
                not primary, filled[row.process_id], row.process_id)
    for row in sorted(rows, key=rank):
        proc = economy.registry.settlement_processes.get(row.process_id)
        if (not proc or row.process_id in private or proc.named_only
                or economy._recipe_missing(town, proc) or not economy._recipe_prerequisites(town, proc)):
            continue
        wage = DAILY_WAGE.get(row.occupation, 6)
        choices = roles.get(row.occupation, ())
        if row.occupation in {"miner", "lumberjack", "farmer"}:
            choices = choices[:1]
        recipe = economy.registry.recipes.get(proc.recipe_id)
        station = proc.station or (recipe.station if recipe else "")
        total = row.workers // max(1, proc.workers)
        if not recipe:
            for item, amount in proc.inputs.items():
                if amount > 0:
                    total = min(total, town.stocks.get(item, 0) // amount)
        for _ in range(min(total - filled[row.process_id], budget // wage)):
            options = [b for uid, b in boards.items() if capacity[uid] > 0 and b.site.function in choices
                       and (not station or station in stations[uid])]
            if not options:
                break
            board = min(options, key=lambda b: (choices.index(b.site.function),
                                                len(b.staff) + len(b.openings), b.site.uid))
            board.openings.append(row)
            capacity[board.site.uid] -= 1
            budget -= wage
    return boards


def _appoint(economy, town, plan, board, applicant, row, minute, speaker=None):
    """A trade and address alone earn nothing. Hours still require normal AI work."""
    applicant.occupation = row.occupation
    applicant.workplace_id = board.site.uid
    room = SettlementPopulationBinder.work_room(plan, board.site)
    applicant.work_room_id = room.uid if room else ""
    skill = careers.trade_key(row.occupation)
    if skill:
        applicant.skills.setdefault(skill, 1)
        applicant.skill_xp.setdefault(skill, 0)
    source = f"{speaker.name} offered" if speaker else f"The {board.title.lower()} board gave"
    economy.history.record("hire", f"{source} {applicant.name} a {row.occupation} job in {town.name}.",
                           minute, town.region_x, town.region_y,
                           [town.uid, applicant.uid, board.site.uid] + ([speaker.uid] if speaker else []),
                           salience=18)


def fill_crews(economy, town, people, rows, slots, private, day):
    """Only before today's aggregate production, after incumbent priority."""
    minute = max(day * 1440, economy.state.clock_minute)
    seekers = [(i, n) for i, n in enumerate(people) if slots[i] < 0 and eligible(economy.state, n, minute)]
    if not seekers or not rows:
        return
    physical = getattr(economy.workplace_logistics, "physicalization", None)
    plan = physical.skeleton_for(town.uid) if physical else None
    if not plan:
        return
    filled = Counter(rows[i].process_id for i in slots if i >= 0)
    boards = _boards(economy, town, plan, people, rows, filled, private)
    indices = {row.process_id: i for i, row in enumerate(rows)}
    # Reuse the Blood/Python career chooser. Only one row per distinct
    # address and process is necessary, regardless of crew size.
    seats = Counter((uid, row.process_id) for uid, b in boards.items() for row in b.openings)
    for index, worker in sorted(seekers, key=lambda pair: priority(economy.state, pair[1])):
        if not seats:
            return
        options = sorted(seats)
        scores = []
        for uid, pid in options:
            process = economy.registry.settlement_processes[pid]
            good = process.priority_good
            gap = max(0, economy.targets.get(good, 30) - town.stocks.get(good, 0))
            skill = careers.trade_key(process.occupation)
            colleagues = [n for n in boards[uid].staff if n.occupation == process.occupation]
            mentor = max((n.skills.get(skill, 0) for n in colleagues), default=0)
            kin = any(n.uid in worker.parents for n in colleagues)
            relief = town.food_stress if good in economy.foods else 0
            scores.extend((gap, mentor, int(kin), worker.skills.get(skill, 0), seats[uid, pid], relief))
        uid, pid = options[economy.industry.apprentice(len(options), scores)[0]]
        seats[uid, pid] -= 1
        if not seats[uid, pid]:
            del seats[uid, pid]
        _appoint(economy, town, plan, boards[uid], worker, rows[indices[pid]], minute)
        slots[index] = indices[pid]


def notices(ai, town, minute):
    """Local reads use prepared plans, address occupants and crew IDs only."""
    physical = ai.settlement_physicalization
    plan = physical.skeleton_for(town.uid) if physical else None
    if not plan:
        return {}
    state, economy = ai.state, ai.economy
    day = minute // 1440
    people = set()
    for site in plan.structures:
        prop = state.properties.get(site.uid)
        if prop:
            people.update(prop.occupants)
    from worldseed.core.coords import WorldPos
    # The physical footprint can sit well away from the regional town anchor.
    # Include unhoused residents across the active settlement's Tier B window.
    people.update(n.uid for n in ai.nearby_npcs(WorldPos(town.x, town.y), 256))
    rows = []
    for proc in economy.registry.settlement_processes.values():
        row = state.labor_reservations.get(f"labor:{town.uid}:{proc.id}")
        if row and row.active and row.assigned_day == day:
            people.update(row.representative_uids)
            rows.append(row)
    staff = [state.npcs[uid] for uid in sorted(people)
             if uid in state.npcs and state.npcs[uid].settlement_id == town.uid]
    filled = Counter(n.assigned_process_id for n in staff if n.alive and n.work_assignment_day == day)
    boards = _boards(economy, town, plan, staff, rows, filled, ())
    # Interviewees start at the next allocation. Count them against demand
    # until their first crew review, without changing today's production.
    queued = Counter(n.occupation for n in staff if n.alive and n.workplace_id and not n.assigned_process_id)
    for uid, board in sorted(boards.items()):
        for row in board.openings.copy():
            if queued[row.occupation]:
                queued[row.occupation] -= 1
                board.openings.remove(row)
    return boards


def interview(ai, first, second, minute):
    """Called only after a successful face-to-face social exchange."""
    worker, lead = (first, second) if first.occupation == "unemployed" else (second, first)
    if (not ai.economy or not lead.workplace_id or worker.settlement_id != lead.settlement_id
            or not eligible(ai.state, worker, minute)):
        return
    town = ai.state.settlements.get(lead.settlement_id)
    board = notices(ai, town, minute).get(lead.workplace_id) if town else None
    if not board or board.foreman is not lead or not board.openings:
        return
    plan = ai.settlement_physicalization.skeleton_for(town.uid)
    _appoint(ai.economy, town, plan, board, worker, board.openings[0], minute, lead)
    worker.work_assignment_day = minute // 1440
    for who, partner in ((worker, lead), (lead, worker)):
        who.memories.append(dict(type="job_offer", subject=partner.uid, minute=minute,
                                 site=board.site.uid, occupation=worker.occupation, salience=12, valence=6))
        del who.memories[:-40]
