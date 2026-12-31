"""One town-funded steward appointment, paid on completion of local work."""
from dataclasses import dataclass

from worldseed.entities.components import Inventory, Vitals
from . import workplace_hiring as hiring, workshop_accounts as books
from .household_economy import DAILY_WAGE
from .industry import duties, steward_grade
from .market_work import LOAD_PER_HOUR

TASKS = ("", "Sort market freight", "Prepare a workshop", "Relieve a tired worker", "Clean the workplace")
GRADES = ("Junior", "Skilled", "Senior")
REFUSALS = ("", "Start between 08:00 and 16:00.", "All six hours worked today.",
            "The town cannot cover this wage.", "All current duties are covered.")


def valid(raw):
    row = raw.get("player_employment", {})
    if not isinstance(row, dict):
        return False
    if not row:
        return True
    attendance = {"today", "last_end"}
    if any(type(row.get(k)) is not int for k in attendance):
        return False
    now = raw.get("clock_minute")
    if type(now) is not int or not 0 <= row["today"] <= 6 or not -1 <= row["last_end"] <= now:
        return False
    if row["today"]:
        if not 480 + row["today"] * 60 <= row["last_end"] % 1440 <= 1020 or row["last_end"] < 0:
            return False
    elif row["last_end"] != -1:
        return False
    if row.keys() == attendance:
        return row["today"] > 0
    ids, counts = {"site", "town", "title"}, {"base", "hired", "total", "earned"}
    if row.keys() != attendance | ids | counts:
        return False
    if any(type(row[k]) is not int or row[k] < 0 for k in counts):
        return False
    if any(not isinstance(row[k], str) or not 1 <= len(row[k]) <= 256 for k in ids):
        return False
    homes, towns = raw.get("properties"), raw.get("settlements")
    if not isinstance(homes, dict) or not isinstance(towns, dict):
        return False
    prop = homes.get(row["site"])
    if (row["town"] not in towns or not isinstance(prop, dict)
            or prop.get("settlement_id") != row["town"]):
        return False
    total = row["total"]
    return (1 <= row["base"] <= 100 and row["hired"] <= now
            and (not total or row["last_end"] >= row["hired"] + total * 60)
            and row["earned"] == total * row["base"] + max(0, total - 12) + max(0, total - 36))


def base_rate(lead):
    return max(1, (DAILY_WAGE.get(lead.occupation, 6) + 7) // 8)


def today(job, minute):
    return job["today"] if job.get("last_end", -1) // 1440 == minute // 1440 else 0


def on_site(sim, uid):
    plan = sim.interiors.current_plan()
    if plan:
        return plan.building_id == uid and plan.floor_index == 0
    return uid in hiring.nearby_sites(sim)


def _end(sim, reason):
    job, now = sim.state.player_employment, sim.clock.minute
    # Switching employers must never grant a second day's worth of shifts.
    sim.state.player_employment = (dict(today=job["today"], last_end=job["last_end"])
                                   if today(job, now) else {})
    town = sim.state.settlements.get(job["town"])
    sim.history.record("employment", reason, now, town.region_x if town else sim.player_pos.x // 512,
                       town.region_y if town else sim.player_pos.y // 512, ["player", job["town"], job["site"]])
    return reason


def review(sim):
    """No remote plan lookups, passive pay or missed-day simulation."""
    job = sim.state.player_employment
    if not job.get("site"):
        if job and not today(job, sim.clock.minute):
            job.clear()
        return
    prop = sim.state.properties.get(job["site"])
    town = sim.state.settlements.get(job["town"])
    site = sim.settlement_physicalization.structure_by_id(job["site"])
    if (not prop or prop.condition <= 20 or prop.settlement_id != job["town"]
            or site is not None and not hiring.posted(sim.state, site)
            or not town or town.population <= 0):
        sim._message(_end(sim, f"Your {job['title']} post ended when the workplace closed."))


def _at_work(sim, npc, site):
    presence = sim.state.interior_actors.get(npc.uid)
    if presence:
        floor = sim.state.interiors.get(presence.space_id)
        return floor and floor.building_id == site.uid and floor.floor_index == 0
    if npc.z:
        return False
    if not site.enclosed and (npc.x, npc.y) in site.footprint:
        return True
    return site.entrance and abs(npc.x - site.entrance[0]) + abs(npc.y - site.entrance[1]) <= 2


def _needs_prep(npc, now):
    if not npc.workshop_days or books.prepared_shift(npc, now):
        return False
    row = npc.workshop_days[-1]
    if row["day"] == now // 1440 and row.get("help_hours", 0) >= 4:
        return False
    book = books.workshop_summary(npc, now)
    return book and book["today"] < book["limit"]


@dataclass(frozen=True)
class Shift:
    duty: int
    wage: int
    grade: int
    reason: int
    worker: object


def quote(sim, board, *, start=None):
    """Observational previews use the reference. Only commands enter the worker."""
    now = sim.clock.minute
    job = sim.state.player_employment
    town = sim.state.settlements[job["town"]]
    load = town.market_load if board.site.function == "market" else 0
    prep = next((n for n in board.staff if _needs_prep(n, now)), None)
    tired = max((n for n in board.staff if n.work_assignment_day == now // 1440
                 and n.work_hours_today and _at_work(sim, n, board.site)),
                key=lambda n: n.rest, default=None)
    fatigue = min(100, max(0, tired.rest)) if tired else 0
    rule = duties if start is None else sim.economy.industry.duties
    minute = now if start is None else start
    values = rule(1, [minute % 1440, today(job, minute), job["total"], job["base"], max(0, town.wealth),
                      load, int(bool(prep)), fatigue, town.sanitation])
    return Shift(*values, prep if values[0] == 2 else tired)


@dataclass(frozen=True)
class Pending:
    job: dict
    start: int
    total: int
    rate: int


def begin(sim, cmd):
    if cmd.actor != sim.player_id:
        return None, "Invalid actor."
    review(sim)
    job = sim.state.player_employment
    now = sim.clock.minute
    if cmd.action == "accept":
        if job.get("site"):
            return None, "Resign from your current post first."
        board = hiring.board_for(sim, cmd.site)
        lead = board.foreman if board else None
        if (not lead or cmd.foreman != lead.uid or lead.uid not in sim.state.introduced_npcs
                or lead.uid not in sim.state.discovered_npcs
                or not (hiring.reachable_foreman(sim, lead.uid)
                        or sim._conversation_target(lead.uid, notify=False) is lead)):
            return None, "Meet the current foreman or return to their workplace board."
        town = sim.state.settlements[lead.settlement_id]
        rate = base_rate(lead)
        if rate != cmd.rate or town.wealth < rate:
            return None, "The terms or town funds changed. Check the offer again."
        sim.state.player_employment = dict(site=cmd.site, town=town.uid, title=board.title, base=rate,
                                           hired=now, total=0, earned=0, today=today(job, now),
                                           last_end=job.get("last_end", -1) if today(job, now) else -1)
        text = f"Hired as {board.title} steward for {rate}c/h. Use Interact at work to start an hour."
        sim.history.record("employment", text, now, town.region_x, town.region_y,
                           ["player", town.uid, cmd.site, lead.uid])
        return None, text
    if not cmd.site or job.get("site") != cmd.site:
        return None, "You do not hold that post."
    if cmd.action == "resign":
        return None, _end(sim, f"You resigned from your {job['title']} post after {job['total']} paid hours.")
    if cmd.action != "work" or not on_site(sim, cmd.site):
        return None, "Report at your workplace board or inside on the ground floor."
    board = hiring.board_for(sim, cmd.site)
    if not board:
        return None, "Your workplace is unavailable."
    shift = quote(sim, board, start=now)
    if shift.reason:
        return None, REFUSALS[shift.reason]
    if shift.wage != cmd.rate or job["last_end"] > now:
        return None, "Review your current hours and pay before starting."
    return Pending(job, now, job["total"], shift.wage), ""


def complete(sim, pending):
    """Re-evaluate at settlement. NPCs can claim the same backlog during the hour."""
    now, job = sim.clock.minute, sim.state.player_employment
    if (job is not pending.job or now != pending.start + 60 or job["total"] != pending.total
            or sim.entities.get(sim.player_id, Vitals).hp <= 0 or not on_site(sim, job["site"])):
        return "Shift interrupted. No wages paid."
    board = hiring.board_for(sim, job["site"])
    if not board:
        return "Workplace unavailable. No wages paid."
    shift = quote(sim, board, start=pending.start)
    if shift.reason or shift.wage != pending.rate:
        return (REFUSALS[shift.reason] or "Terms changed.") + " No wages paid."
    town = sim.state.settlements[job["town"]]
    if shift.duty == 1:
        town.market_load -= LOAD_PER_HOUR
    elif shift.duty == 2:
        row = books.open_day(shift.worker, now // 1440)
        row["help_hours"] += 1
    elif shift.duty == 3:
        shift.worker.rest -= 12
    else:
        town.sanitation += 1
    town.wealth -= shift.wage
    sim.entities.get(sim.player_id, Inventory).add("core:copper_coin", shift.wage)
    sim.economy.record_transaction(town.uid, "player_wage", town.uid, "player",
                                   copper_value=shift.wage, minute=now)
    job.update(today=today(job, now) + 1, last_end=now, total=job["total"] + 1,
               earned=job["earned"] + shift.wage)
    text = f"{TASKS[shift.duty]} · Paid {shift.wage}c · {job['today']}/6 hours today."
    if job["total"] in (12, 36):
        message = f"Promoted to {GRADES[shift.grade+1]} steward. Next hour pays {shift.wage+1}c."
        sim.history.record("employment", message, now, town.region_x, town.region_y,
                           ["player", town.uid, job["site"]])
        text += " " + message
    return text
