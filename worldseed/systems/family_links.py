"""Sparse named family edges. No placeholder ancestors or duplicate residents."""
from worldseed.core.rng import hash_u64
from .names import HUMAN_LAST

_ROOTS = ("Alder", "Apple", "Ash", "Briar", "Broom", "Cloud", "Crow", "Dawn",
          "Elder", "Fern", "Flint", "Fox", "Frost", "Hazel", "Holly", "Lark",
          "Marsh", "Moss", "Oak", "Pine", "Reed", "Rowan", "Silver", "Wolf")
_ENDINGS = ("bank", "barrow", "berry", "brook", "burn", "croft", "dale", "den",
            "fall", "field", "ford", "gate", "grove", "hall", "hill", "ley",
            "mere", "mill", "moor", "ridge", "stead", "water", "wick", "wood")


def surname(seed, town, lineage):
    n = hash_u64(seed, "lineage-surname", town.culture_id, lineage)
    return _ROOTS[n % len(_ROOTS)] + _ENDINGS[(n // len(_ROOTS)) % len(_ENDINGS)]


def found_lineage(seed, town, person, index, known):
    person.lineage_uid = f"lineage:{town.uid}:{index}"
    # Keep hand-authored characters, established saves and introductions intact.
    given, _, last = person.name.partition(" ")
    if person.uid not in known and not person.backstory and last in HUMAN_LAST:
        person.name = f"{given} {surname(seed, town, person.lineage_uid)}"


def bond(a, b, affection, trust, obligation):
    for left, right in ((a, b), (b, a)):
        rel = left.relationships.setdefault(right.uid, {})
        for key, minimum in (("affection", affection), ("trust", trust), ("obligation", obligation),
                             ("familiarity", 60)):
            rel[key] = max(rel.get(key, 0), minimum)
        rel.setdefault("fear", 0)
        rel.setdefault("respect", 0)


def _extended(a, b, role, inverse, *, by_marriage=False):
    if a.uid == b.uid or b.uid in a.kinship or a.uid in b.kinship:
        return
    a.kinship[b.uid] = role
    b.kinship[a.uid] = inverse
    if by_marriage and (a.relationships.get(b.uid) or b.relationships.get(a.uid)):
        # Becoming an in-law does not settle an existing feud.
        return
    bond(a, b, 24, 25, 12)


def parent_link(people, parent, child):
    if parent.uid not in child.parents:
        child.parents.append(parent.uid)
    if child.uid not in parent.children:
        parent.children.append(child.uid)
    parent.kinship[child.uid] = "child"
    child.kinship[parent.uid] = "parent"
    bond(parent, child, 45, 55, 50)
    # Direct ties influence the existing social and protection decisions.
    for uid in parent.children:
        if uid in people:
            _extended(people[uid], child, "sibling", "sibling")
    for uid in parent.parents:
        if uid in people:
            _extended(people[uid], child, "grandchild", "grandparent")
    for uid in child.children:
        if uid in people:
            _extended(parent, people[uid], "grandchild", "grandparent")


def recent_ancestry(people, person):
    """Two generations protect siblings, aunts, uncles and first cousins."""
    ancestors = {person.uid, *person.parents}
    for uid in person.parents:
        if uid in people:
            ancestors.update(people[uid].parents)
    return ancestors


def related(a, b, ancestry):
    if b.uid in a.children or a.uid in b.children:
        return True
    if a.kinship.get(b.uid) in ("stepchild", "stepparent", "parent_in_law", "child_in_law"):
        return True
    if not ancestry[a.uid].isdisjoint(ancestry[b.uid]):
        return True
    # Same founding line is protected even with missing parent edges in old saves.
    return bool(a.lineage_uid and a.lineage_uid == b.lineage_uid)


def court(a, b, minute):
    for left, right in ((a, b), (b, a)):
        rel = left.relationships.setdefault(right.uid, {})
        for key, change in (("affection", 6), ("trust", 4), ("familiarity", 8)):
            rel[key] = min(100, rel.get(key, 0) + change)
        for key in ("fear", "respect", "obligation"):
            rel.setdefault(key, 0)
        left.memories.append(dict(type="courtship", subject=right.uid, minute=minute, salience=10, valence=6))
        del left.memories[:-40]


def family_by_marriage(state, a, b):
    """Attach missing links on a new union or when binding an existing family."""
    for left, right in ((a, b), (b, a)):
        for uid in right.parents:
            if uid in state.npcs:
                _extended(left, state.npcs[uid], "parent_in_law", "child_in_law", by_marriage=True)
        for uid in right.children:
            if uid in state.npcs and uid not in left.children:
                _extended(left, state.npcs[uid], "stepchild", "stepparent", by_marriage=True)


def marry(state, a, b, minute):
    for left, right in ((a, b), (b, a)):
        left.spouse_uid = right.uid
        left.marriages[right.uid] = minute
        left.kinship[right.uid] = "spouse"
    family_by_marriage(state, a, b)
    bond(a, b, 45, 50, 35)
    # Founders can pool purses at first binding. A later marriage never
    # redirects a paid delivery, home, or existing private account.
    if a.family_uid and b.family_uid not in state.households and a.family_uid not in state.households:
        b.family_uid = a.family_uid
