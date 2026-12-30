"""Read the discovered portion of a named family, without loading any region."""
from collections import deque

from worldseed.core.clock import DAYS_PER_YEAR, MINUTES_PER_DAY


def _year(minute):
    return 1 + minute // (MINUTES_PER_DAY * DAYS_PER_YEAR)


def _life(state, person):
    detail = "age" if person.alive else "died at"
    text = f"{person.name}, {detail} {person.age}"
    if person.birth_minute >= 0:
        text += f", born Y{_year(person.birth_minute)}"
    if not person.alive:
        grave = state.graves.get("grave:" + person.uid)
        if grave:
            text += f", died Y{_year(grave.death_minute)}"
    return text


def _role(up, down):
    if up and down:
        if up == down == 1:
            return "Sibling"
        if up == 2 and down == 1:
            return "Aunt or uncle"
        if up == 1 and down == 2:
            return "Niece or nephew"
        if min(up, down) > 1:
            return "Cousin"
        return "Relative"
    if max(up, down) > 4:
        return ("Ancestor" if up else "Descendant") + f" ({max(up, down)} generations)"
    base = "parent" if up else "child"
    depth = max(up, down)
    return (("great-" * max(0, depth - 2)) + ("grand" if depth > 1 else "") + base).capitalize()


def _connections(person):
    for uid in person.parents:
        yield uid, "parent"
    for uid in person.children:
        yield uid, "child"
    if person.spouse_uid:
        yield person.spouse_uid, "spouse"
    for uid in sorted(person.marriages):
        if uid != person.spouse_uid:
            yield uid, "former spouse"


def family_rows(state, root, known, *, full=True):
    """Every discovered parent-child and marriage edge, including second parents.

    Traverse a known actor only once. A visited person can still have another
    edge into a different branch. Never expand an undiscovered intermediary.
    """
    if root.uid not in known:
        return []
    people = state.npcs
    pending = deque([(root, (0, 0))])
    visited = {root.uid}
    edges = set()
    rows = []
    while pending:
        person, lineage = pending.popleft()
        for uid, role in _connections(person):
            edge = tuple(sorted((person.uid, uid)))
            if edge in edges or uid == person.uid:
                continue
            edges.add(edge)
            if uid not in known or uid not in people:
                if person is root:
                    rows.append((role.capitalize(), "Unknown relative"))
                continue
            other = people[uid]
            branch = None
            if role in ("spouse", "former spouse"):
                if not other.alive:
                    role = "late spouse"
            elif lineage is not None:
                up, down = lineage
                if role == "child":
                    branch = (up, down + 1)
                elif not down:
                    branch = (up + 1, 0)
            label = _role(*branch) if branch else role.capitalize()
            if uid in visited:
                label = "Also linked"
            detail = _life(state, other)
            if person is not root:
                detail += f"  /  {role} of {person.name}"
            if "spouse" in role and person.marriages.get(uid, -1) >= 0:
                detail += f"  /  married Y{_year(person.marriages[uid])}"
            rows.append((label, detail))
            if full and uid not in visited:
                visited.add(uid)
                pending.append((other, branch))
    for memory in reversed(root.memories):
        if memory.get("type") == "inheritance":
            uid = memory.get("subject")
            source = people[uid].name if uid in known and uid in people else "a relative"
            money = memory.get("copper", 0)
            titles = memory.get("titles", 0)
            parts = ([f"{money}c"] if money else []) + ([f"{titles} title" + ("s" if titles != 1 else "")] if titles else [])
            if parts:
                rows.append(("Inherited", f"{' and '.join(parts)} from {source}"))
    return rows or [("Family", "No known relatives")]
