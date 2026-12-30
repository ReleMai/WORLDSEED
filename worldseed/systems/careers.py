"""Career decisions consume the existing occupation, work hours and skill ledgers."""
from collections import Counter
from functools import lru_cache


def work_title(npc):
    """Show a live job even when the worker has no permanent trade."""
    if getattr(npc, "employment", None):
        return "market porter" if npc.employment["role"] == "market" else "workshop assistant"
    return npc.occupation.replace("_", " ")


@lru_cache(maxsize=64)
def trade_key(occupation):
    from worldseed.systems.professions import SettlementProfessionSystem
    from worldseed.systems.npc_progression import SPECIALTIES
    names = SettlementProfessionSystem.SKILLS.get(occupation)
    if names:
        return names[0]
    return SPECIALTIES.get(occupation, "") if occupation != "child" else ""


def grade(rank):
    return "Master" if rank >= 9 else "Expert" if rank >= 6 else "Journeyman" if rank >= 3 else "Apprentice"


def premium(rank):
    return 4 if rank >= 9 else 2 if rank >= 6 else 1 if rank >= 3 else 0


def craft_minutes(npc, duration):
    # A career step saves a twentieth of setup and handling time. A trained
    # specialist still has to occupy the actual station and use all inputs.
    rank = _rank(npc, trade_key(npc.occupation))
    return max(10, duration - duration * (rank // 3) // 20)


def _specialty(scores):
    if scores:
        role = max(scores, key=scores.get)
        if scores[role] >= 6 and 2 * scores[role] > sum(scores.values()):
            return role
    return None


def _rank(npc, key):
    return max(0, min(10, npc.skills.get(key, 0)))


def specialty(members):
    """One experienced artisan or a concentration of trained household members."""
    scores = Counter()
    for npc in members:
        if npc.age >= 16 and npc.alive and not npc.migration_uid and (key := trade_key(npc.occupation)):
            scores[npc.occupation] += 1 + _rank(npc, key)
    return _specialty(scores)


def review_shifts(count, rows):
    """Review whole households from opening ranks so teaching is order-independent."""
    out = []
    at = 0
    while at < 6 * count:
        end = at
        scores, mentors = Counter(), Counter()
        while end < 6 * count and rows[end] == rows[at]:
            role, rank = rows[end + 1:end + 3]
            scores[role] += 1 + rank
            mentors[role] = max(mentors[role], rank)
            end += 6
        focus = _specialty(scores)
        for offset in range(at, end, 6):
            _, role, rank, xp, hours, wage = rows[offset:offset + 6]
            # Tutors help more when the apprentice is far behind. A promotion
            # earned today affects tomorrow's contract, never yesterday's pay.
            gross = max(1, hours * wage // 8) if hours else 0
            extra = hours * premium(rank) // 8
            if hours and rank < 10:
                mentor = min(4, (mentors[role] - rank) // 2)
                practice = (hours * (4 + 2 * mentor + 2 * (role == focus)) + 7) // 8
                xp += practice
                while rank < 10 and xp >= 70 + 28 * rank:
                    xp -= 70 + 28 * rank
                    rank += 1
            out.extend((gross, extra, rank, xp))
        at = end
    return out


def payroll(system, households, minute, wages):
    """One salary and skills batch across all households crossing this boundary."""
    day = minute // 1440
    jobs, rows = [], []
    for group, home in enumerate(households):
        if home.last_income_minute // 1440 >= day or home.settlement_id not in system.state.settlements:
            continue
        staff = [n for n in system._members(home) if n.age >= 16 and not n.migration_uid
                 and n.settlement_id == home.settlement_id and trade_key(n.occupation)]
        if not any(n.work_assignment_day == day - 1 and n.work_hours_today > 0 for n in staff):
            continue
        role = -1
        last = None
        for n in sorted(staff, key=lambda n: (n.occupation, n.uid)):
            if n.occupation != last:
                role += 1
                last = n.occupation
            skill = trade_key(n.occupation)
            hours = min(12, n.work_hours_today) if n.work_assignment_day == day - 1 else 0
            jobs.append((n.uid, skill))
            rows.extend((group, role, _rank(n, skill), max(0, n.skill_xp.get(skill, 0)),
                         max(0, hours), wages.get(n.occupation, 6)))
    if not jobs:
        return {}
    solve = getattr(getattr(system.economy, "industry", None), "shifts", review_shifts)
    results = solve(len(jobs), rows)
    return {uid: (skill, *results[4*i:4*i + 4]) for i, (uid, skill) in enumerate(jobs)}


def apprenticeship(count, rows):
    """Prefer open trades, food relief, and teachers with transferable experience."""
    best, choice = -1, -1
    for i in range(count):
        demand, mentors, parent, skill, vacancies, relief = rows[6*i:6*i + 6]
        score = min(60, demand) + 5 * mentors + 16 * parent + 4 * skill
        score += min(4, vacancies) * 4 + relief
        if score > best:
            best, choice = score, i
    return [choice]


def place_apprentices(economy, town, workers, processes, pressure, day):
    """Children reaching working age can join a trade. Never create a job slot."""
    students = workers.get("child")
    if not students:
        return
    from worldseed.systems.settlement_population import SettlementPopulationBinder
    physical = getattr(economy.workplace_logistics, "physicalization", None)
    plan = physical.skeleton_for(town.uid) if physical else None
    sites = {s.function for s in plan.structures if not s.destroyed} if plan else None
    openings = {}
    for occupation, choices in sorted(processes.items()):
        if sites is not None and sites.isdisjoint(SettlementPopulationBinder.WORK_FUNCTIONS.get(occupation, ())):
            continue
        gap = max((economy.targets.get(p.priority_good, 30) - town.stocks.get(p.priority_good, 0)
                   + pressure.get(p.priority_good, 0) for p in choices
                   if not p.knowledge or p.knowledge in town.knowledge), default=0)
        if gap > 0 and trade_key(occupation):
            openings[occupation] = gap
    for n in sorted(students.copy(), key=lambda n: n.uid):
        if n.age < 16 or n.migration_uid or n.employment or n.workplace_id or n.assigned_process_id:
            continue
        options, rows = [], []
        for occupation, gap in openings.items():
            colleagues = workers.get(occupation, ())
            vacancies = town.labor_pool.get(occupation, 0) - len(colleagues)
            if vacancies <= 0:
                continue
            skill = trade_key(occupation)
            kin = [t for t in colleagues if t.hp > 40 and not t.migration_uid
                   and (t.uid in n.parents or n.family_uid and t.family_uid == n.family_uid)]
            mentor = max((_rank(t, skill) for t in kin), default=0)
            relief = town.food_stress if occupation in {"farmer", "fisher", "hunter"} else 0
            rows.extend((gap, mentor, int(any(t.uid in n.parents for t in kin)),
                         _rank(n, skill), vacancies, relief))
            options.append(occupation)
        if not options:
            continue
        role = options[economy.industry.apprentice(len(options), rows)[0]]
        n.occupation = role
        n.skills.setdefault(trade_key(role), 1)
        n.skill_xp.setdefault(trade_key(role), 0)
        students.remove(n)
        workers[role].append(n)
        economy.history.record("apprenticeship", f"{n.name} entered training as a {role} in {town.name}.",
                               day * 1440, town.region_x, town.region_y, [n.uid, town.uid], salience=14)
