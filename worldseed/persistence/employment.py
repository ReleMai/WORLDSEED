"""Check optional Dev75 labor contracts and in-transit household ownership."""


def _offer(job):
    return (isinstance(job, dict) and job.get("role") in ("market", "workshop")
            and isinstance(job.get("site"), str) and job["site"]
            and type(job.get("rate")) is int and 1 <= job["rate"] <= 12)


def employment_issues(npcs, towns, households, moves):
    claimed = set()
    traveling = {}
    for key, row in moves.items():
        job = row.get("job", {})
        if job == {} and row.get("reason") != "employment":
            continue
        members = row.get("npc_uids")
        if (not _offer(job) or row.get("reason") != "employment"
                or row.get("status") not in ("gathering", "traveling", "arrived", "cancelled")
                or not isinstance(members, list) or len(members) != row.get("count")
                or not all(isinstance(u, str) and u in npcs for u in members)
                or len(set(members)) != len(members) or job.get("worker") not in members
                or not all(isinstance(job.get(k), str) for k in ("home", "previous_home", "family", "employer"))
                or job["family"] not in households or type(job.get("returning")) is not bool
                or (job["employer"] not in (towns if job["role"] == "market" else npcs))
                or not isinstance(row.get("route_id"), str) or not row["route_id"]
                or row.get("wealth") != 0):
            yield f"invalid employment migration: {key}"
            continue
        if row["status"] == "traveling":
            for uid in members:
                n = npcs[uid]
                if (uid in traveling or n.get("migration_uid") != key or n.get("family_uid") != job["family"]
                        or n.get("settlement_id") or n.get("home_id") or n.get("employment")):
                    yield f"inconsistent traveling household: {key}"
                traveling[uid] = key
    for uid, n in npcs.items():
        if n.get("migration_uid", "") != traveling.get(uid, ""):
            yield f"orphan employment journey: {uid}"
        job = n.get("employment", {})
        if job == {}:
            continue
        employer = n.get("employer_id")
        if (not _offer(job) or not isinstance(employer, str) or employer == uid or employer in claimed
                or employer not in (towns if job["role"] == "market" else npcs)
                or (job["role"] == "market" and employer != n.get("settlement_id"))
                or not all(type(job.get(k)) is int for k in
                           ("since_day", "reserved_day", "paid_day", "hours", "paid", "last_paid"))
                or not 0 <= job["since_day"] <= job["reserved_day"]
                or job["last_paid"] < -1 or job["paid_day"] != job["last_paid"] // 1440
                or not 0 <= job["hours"] <= 4 or job["paid"] < job["hours"]
                or bool(job["hours"]) != (job["paid_day"] >= 0)):
            yield f"invalid employment terms: {uid}"
            continue
        claimed.add(employer)
