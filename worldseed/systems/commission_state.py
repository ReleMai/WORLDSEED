"""Persistent work promises. An active row holds the issuer's prepaid copper."""
from __future__ import annotations

from dataclasses import dataclass, fields

ACTIVE_LIMIT = 4
HISTORY_LIMIT = 24
DEADLINE = {"gather": 2 * 1440, "craft": 3 * 1440}
FINISHED = {"delivered", "expired", "withdrawn", "cancelled"}


@dataclass(slots=True)
class Commission:
    uid: str
    town: str
    npc: str
    faction: str
    issuer: str
    kind: str
    item: str
    recipe: str
    quantity: int
    copper: int
    reason: str
    lesson: str
    accepted: int
    deadline: int
    progress: int = 0
    status: str = "active"
    closed: int = -1


def valid_commissions(raw):
    """Check saved quantities and references without materializing the world."""
    reputation = raw.get("player_faction_reputation", {})
    rows = raw.get("player_commissions", {})
    if not isinstance(rows, dict) or not isinstance(reputation, dict):
        return False
    if any(uid not in raw.get("factions", {}) or type(value) is not int or not -100 <= value <= 100
           for uid, value in reputation.items()):
        return False
    active = set()
    names = {f.name for f in fields(Commission)}
    numbers = {"quantity", "copper", "accepted", "deadline", "progress", "closed"}
    for uid, row in rows.items():
        if (not isinstance(row, dict) or set(row) != names
                or any(type(row[key]) is not int for key in numbers)
                or any(not isinstance(row[key], str) or len(row[key]) > 512 for key in names - numbers)):
            return False
        if (row["uid"] != uid or not uid.startswith("core:commission:")
                or not row["issuer"] or not row["item"] or row["kind"] not in DEADLINE
                or bool(row["recipe"]) != (row["kind"] == "craft")
                or not 1 <= row["quantity"] <= 4 or row["copper"] < 1
                or not 0 <= row["progress"] <= row["quantity"] or row["accepted"] < 0
                or row["deadline"] != row["accepted"] + DEADLINE[row["kind"]]):
            return False
        if row["status"] == "active":
            if (row["closed"] != -1 or row["town"] not in raw.get("settlements", {})
                    or (row["npc"] and row["npc"] not in raw.get("npcs", {}))
                    or row["item"] in active):
                return False
            active.add(row["item"])
        elif (row["status"] not in FINISHED or row["closed"] < row["accepted"]
              or (row["status"] == "delivered" and row["progress"] != row["quantity"])):
            return False
    return len(active) <= ACTIVE_LIMIT and len(rows) - len(active) <= HISTORY_LIMIT
