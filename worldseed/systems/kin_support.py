"""Seasonal assistance between nearby related households, including in-laws."""
from .family_rules import SUPPORT
from .household_economy import record_work_trade


def _already_helped(home, minute):
    return any(entry.get("minute") == minute and entry.get("kind") in {"kin_gift", "kin_support"}
               for entry in home.ledger)


def help_relatives(state, towns, minute, decide):
    """Quote all eligible edges before paying. One transfer per household."""
    if not state.households:
        return
    rows, proposals = [], []
    for sid in sorted(towns):
        for person in towns[sid]:
            home = state.households.get(person.family_uid)
            if not home or person.uid not in home.member_uids or home.settlement_id != sid:
                continue
            need = min(100, max(home.hardship_score, 10 * home.days_short, 20 * home.food_shortage))
            if need < 40 or _already_helped(home, minute):
                continue
            for uid in person.kinship:
                giver = state.npcs.get(uid)
                if (not giver or not giver.alive or giver.age < 18 or giver.migration_uid
                        or giver.family_uid == person.family_uid or giver.settlement_id != sid):
                    continue
                source = state.households.get(giver.family_uid)
                if (not source or source.settlement_id != sid or giver.uid not in source.member_uids
                        or source.food_shortage or source.days_short or _already_helped(source, minute)):
                    continue
                surplus = giver.wealth - max(12, 4 * len(source.member_uids))
                if surplus < 4:
                    continue
                rel = giver.relationships.get(person.uid, {})
                rows.extend((min(surplus, 1000000), max(0, min(100, source.hardship_score)),
                             max(-100, min(100, rel.get("trust", 0))),
                             max(0, min(100, rel.get("obligation", 0))),
                             max(0, min(100, rel.get("fear", 0))), need))
                proposals.append((need, person, giver))
    if not rows:
        return
    bids = decide(SUPPORT, rows)
    ranked = sorted(zip(proposals, bids), key=lambda row: (-row[0][0], -row[1],
                                                           row[0][1].uid, row[0][2].uid))
    paid = set()
    for (_, person, giver), amount in ranked:
        if not amount or person.family_uid in paid or giver.family_uid in paid:
            continue
        paid.update((person.family_uid, giver.family_uid))
        giver.wealth -= amount
        person.wealth += amount
        for actor, other, kind in ((giver, person, "kin_gift"), (person, giver, "kin_support")):
            record_work_trade(state, actor, minute, kind, amount, {})
            actor.memories.append(dict(type=kind, subject=other.uid, copper=amount, minute=minute,
                                       salience=25, valence=5))
            del actor.memories[:-40]
        tie = person.relationships.setdefault(giver.uid, {})
        tie["trust"] = min(100, tie.get("trust", 0) + 2)
        tie["obligation"] = min(100, tie.get("obligation", 0) + amount)
