"""Match paid support work to unassigned adults, using existing purses and labor."""
from collections import defaultdict

from worldseed.systems import market_work, workshop_accounts
from worldseed.systems.household_economy import record_work_trade
from worldseed.systems.npc_metabolism import daily_food_cost

# Watches and public services earn ordinary service pay without a production row.
SERVICES = {"guard", "merchant", "priest", "scholar", "healer", "cook", "migrant"}


def available(npc):
    return (npc.alive and npc.age >= 16 and npc.hp > 40 and npc.occupation not in SERVICES
            and not npc.assigned_process_id and not npc.migration_uid and not npc.employment
            and not npc.work_hours_today and npc.goal != "migrate"
            and not any(t.get("dock_ship") for t in getattr(npc,"tasks",())))


def priority(state, npc):
    home = state.households.get(npc.family_uid)
    return (-home.days_short if home else 0, -home.hardship_score if home else 0, npc.wealth, npc.uid)


def claim_slot(town):
    spare = town.labor_pool.get("general", 0)
    if spare <= 0:
        return False
    town.unemployment = town.labor_pool["general"] = spare - 1
    town.labor_pool["support"] = town.labor_pool.get("support", 0) + 1
    return True


class EmploymentSystem:
    """One part-time opening per busy business, reviewed at each labor reset."""

    def __init__(self, economy, households, migration):
        from worldseed.systems.job_migration import JobMigration
        self.state = economy.state
        self.economy = economy
        self.households = households
        self.migration = migration
        economy.employment = migration.employment = self
        self.moves = JobMigration(self)

    def announce(self, kind, message, minute, town, *subjects):
        self.economy.history.record(kind, message, minute, town.region_x, town.region_y,
                                    [town.uid, *subjects], salience=18)

    def _shop(self, owner, town, minute, rate):
        site = self.state.properties.get(owner.workplace_id)
        if (not owner.workshop_days or not owner.alive or owner.employment or not site
                or site.settlement_id != town.uid or site.capacity < 2 or site.condition <= 20
                or owner.wealth < 4 * rate or not owner.assigned_process_id):
            return None
        book = workshop_accounts.workshop_summary(owner, minute)
        if (not book or book["limit"] < 2 or book["reason"] or book["batches"] < 2
                or min(book["cash_profit"], book["operating_margin"]) < 4 * rate):
            return None
        proc = self.economy.registry.settlement_processes.get(owner.assigned_process_id)
        if not proc or town.stocks.get(proc.priority_good, 0) >= self.economy.targets.get(proc.priority_good, 30):
            return None
        return dict(role="workshop", site=site.uid, employer=owner.uid, rate=rate)

    def offer(self, town, employer, minute, rate):
        """Requote the vacancy when the household reaches its destination."""
        if employer == town.uid:
            if town.market_load >= 4 * market_work.LOAD_PER_HOUR and town.wealth >= 4 * rate:
                return dict(role="market", site=town.uid, employer=town.uid, rate=rate)
        else:
            owner = self.state.npcs.get(employer)
            if owner and owner.settlement_id == town.uid:
                return self._shop(owner, town, minute, rate)

    def hire(self, town, npc, offer, minute):
        if not available(npc) or npc.settlement_id != town.uid or not claim_slot(town):
            return False
        day = minute // 1440
        npc.employer_id = offer["employer"]
        npc.employment = dict(role=offer["role"], site=offer["site"], rate=offer["rate"],
                              since_day=day, reserved_day=day, paid_day=-1, paid=0, hours=0, last_paid=-1)
        npc.work_assignment_day = day
        self.announce("hire", f"{npc.name} took {offer['role']} work in {town.name} "
                      f"for {offer['rate']}c per hour.", minute, town, npc.uid, npc.employer_id)
        return True

    def release(self, town, npc, minute, reason):
        if not npc.employment:
            return
        self.announce("job_end", f"{npc.name}'s {npc.employment['role']} shift ended in {town.name}. "
                      f"{reason}", minute, town, npc.uid, npc.employer_id)
        npc.employer_id = ""
        npc.employment = {}
        npc.tasks[:] = [t for t in npc.tasks if not t.get("hired_by")]

    def settle_remote(self, npc, town, minute):
        # The previous full day is over. Only aggregate market handling can be
        # folded. A workshop lease still requires a real local preparation hour.
        job = npc.employment
        day = minute // 1440 - 1
        if (job["role"] != "market" or job["reserved_day"] != day or job["paid_day"] == day
                or job["since_day"] >= day or town.uid in getattr(self.households.physicalization,
                                                                   "active_settlement_ids", ())):
            return
        for hour in range(10, 14):
            if not self._pay(npc, town, day * 1440 + hour * 60):
                break

    def daily_update(self, minute):
        day = minute // 1440
        residents = defaultdict(list)
        for n in self.state.npcs.values():
            if n.settlement_id and (n.alive or n.employment):
                residents[n.settlement_id].append(n)
        # A traveling offer occupies its vacancy, but earns no wage on the road.
        reserved = {c.job["employer"] for c in self.state.migration_cohorts.values()
                    if c.job and c.status in {"gathering", "traveling"} and not c.job["returning"]}
        vacancies = defaultdict(list)
        candidates = defaultdict(list)
        for town in sorted(self.state.settlements.values(), key=lambda t: t.uid):
            people = sorted(residents[town.uid], key=lambda n: n.uid)
            if town.population <= 0 or not people and town.market_load < 4 * market_work.LOAD_PER_HOUR:
                continue
            rate = max(2, min(12, (daily_food_cost(self.households, town) + 3) // 4))
            offers = {}
            used_sites = set()
            for owner in people:
                if owner.workshop_days and owner.workplace_id not in used_sites:
                    offer = self._shop(owner, town, minute, rate)
                    if offer:
                        offers[owner.uid] = offer
                        used_sites.add(offer["site"])
            market = self.offer(town, town.uid, minute, rate)
            if market:
                offers[town.uid] = market
            for n in people:
                job = n.employment
                if not job:
                    continue
                if not n.alive or n.hp <= 40 or n.assigned_process_id:
                    self.release(town, n, minute, "Worker unavailable.")
                    continue
                self.settle_remote(n, town, minute)
                offer = offers.get(n.employer_id)
                if not offer or offer["site"] != job["site"]:
                    self.release(town, n, minute, "Orders or hiring funds ran short.")
                elif day - max(job["since_day"], job["paid_day"]) >= 3:
                    offers.pop(n.employer_id, None)
                    self.release(town, n, minute, "No shift completed for three days.")
                elif job["reserved_day"] != day and not claim_slot(town):
                    self.release(town, n, minute, "No spare labor capacity.")
                else:
                    job.update(reserved_day=day, rate=rate)
                    offers.pop(n.employer_id, None)
            available_here = sorted((n for n in people if available(n)), key=lambda n: priority(self.state, n))
            for employer, offer in offers.items():
                if employer in reserved or town.labor_pool.get("general", 0) <= 0:
                    continue
                owner = self.state.npcs.get(employer)
                worker = next((n for n in available_here if n.uid != employer and not n.employment
                               and not (owner and owner.family_uid and owner.family_uid == n.family_uid)), None)
                if worker:
                    self.hire(town, worker, offer, minute)
                else:
                    vacancies[town.uid].append(offer)
            candidates[town.uid] = [n for n in available_here if not n.employment]
        if vacancies:
            self.moves.match(vacancies, candidates, minute)

    def _target(self, town, job):
        if job["role"] == "market":
            return self.households.commerce.market_position(town) if self.households.commerce else None
        frontage = getattr(self.households.physicalization, "frontage_for", None)
        return frontage(job["site"]) if frontage else None

    def plan(self, npc, town, minute):
        job = npc.employment
        day = minute // 1440
        if (job["reserved_day"] != day or minute % 1440 >= 1380 or
                (job["paid_day"] == day and job["hours"] >= 4)):
            return []
        if job["role"] == "market" and town.market_load < market_work.LOAD_PER_HOUR:
            return []
        if job["role"] == "workshop":
            owner = self.state.npcs.get(npc.employer_id)
            book = workshop_accounts.workshop_summary(owner, minute) if owner else None
            if not book or book["today"] >= book["limit"] or workshop_accounts.prepared_shift(owner, minute):
                return []
        pos = self._target(town, job)
        if not pos:
            return []
        return [dict(kind="move", physical_path=True, x=pos.x, y=pos.y, z=pos.z, hired_by=npc.employer_id),
                dict(kind="perform", action="hired_shift", hired_by=npc.employer_id, shift_day=day)]

    def complete(self, npc, town, task, minute):
        start = task.get("started_minute")
        if (not npc.employment or task.get("settled") or task.get("hired_by") != npc.employer_id
                or start is None or minute < start + 60 or start // 1440 != minute // 1440
                or task.get("shift_day") != minute // 1440 or npc.uid in self.state.interior_actors):
            return False
        target = self._target(town, npc.employment)
        if not target or npc.z != target.z or abs(npc.x - target.x) + abs(npc.y - target.y) > 1:
            return False
        task["settled"] = self._pay(npc, town, minute)
        if task["settled"] and npc.metabolism:
            npc.metabolism["effort"] = min(3000, npc.metabolism["effort"] + 30)
        return task["settled"]

    def _pay(self, npc, town, minute):
        job, day = npc.employment, minute // 1440
        if (not npc.alive or npc.settlement_id != town.uid or job["reserved_day"] != day
                or (job["last_paid"] >= 0 and minute - job["last_paid"] < 60)):
            return False
        rate = job["rate"]
        hours = job["hours"] if job["paid_day"] == day else 0
        if hours >= 4:
            return False
        if job["role"] == "market":
            if town.market_load < market_work.LOAD_PER_HOUR or town.wealth < rate:
                return False
            town.market_load -= market_work.LOAD_PER_HOUR
            payer = town
        else:
            payer = self.state.npcs.get(npc.employer_id)
            site = self.state.properties.get(job["site"])
            if (not payer or not payer.alive or payer.settlement_id != town.uid or payer.wealth < rate
                    or payer.workplace_id != job["site"] or not site or site.condition <= 20):
                return False
            row = workshop_accounts.open_day(payer, day)
            if row["help_hours"] >= 4:
                return False
            row["help_hours"] += 1
            row["payroll"] += rate
            record_work_trade(self.state, payer, minute, "workshop_payroll", rate, {})
        payer.wealth -= rate
        npc.wealth += rate
        job.update(paid_day=day, hours=hours + 1, paid=job["paid"] + rate, last_paid=minute)
        kind = job["role"] + "_wage"
        record_work_trade(self.state, npc, minute, kind, rate, {})
        self.economy.record_transaction(town.uid, kind, payer.uid, npc.uid, copper_value=rate, minute=minute)
        npc.needs["purpose"] = max(0, npc.needs.get("purpose", 0) - 14)
        return True
