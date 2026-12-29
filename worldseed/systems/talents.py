"""Bounded, data-driven discipline trees. Bit positions are part of the save format."""
from dataclasses import dataclass
from functools import lru_cache

from worldseed.core.clock import GameClock
from .skill_catalog import SKILLS

# Each group forks into learning and application. Mastery requires both arms.
BRANCHES = ("Foundations", "Day", "Night", "Spring", "Summer", "Autumn", "Winter", "Fellowship")
CONDITIONS = ("Always", "Unhurt", "Wounded", "Well fed", "Hungry")
TITLES = ("Experience", "Study", "Precision", "Insight", "Resolve", "Mastery")
PARENTS = ((), (0,), (0,), (1,), (2,), (3, 4))
SIZE = len(BRANCHES) * len(CONDITIONS) * len(TITLES)
# These disciplines keep independent training ledgers without d20 checks.
LEGACY = frozenset(("swimming", "fishing", "salvaging", "butchery", "field_dressing"))


@dataclass(frozen=True, slots=True)
class Talent:
    id: str
    skill: str
    index: int
    title: str
    branch: str
    condition: str
    effect: str
    requires: tuple[str, ...]


def _parents(index):
    group, kind = divmod(index, 6)
    if kind:
        return tuple(group * 6 + p for p in PARENTS[kind])
    if group % 5:
        return (group // 5 * 30,)
    return (0,) if group else ()


def identity(key, index):
    return f"core:talent:{key}:{index}"


@lru_cache(maxsize=12)
def tree(skill):
    """Materialize only the requested chapter. No node objects in each save."""
    discipline = SKILLS[skill]
    effects = (
        "+1 character XP on use.",
        "+1 skill XP, converted to character XP at rank 10.",
        f"+1 to {discipline.title} proficiency, up to +3.",
        "+1 bonus skill XP." if skill in LEGACY else "+1 to training and social checks, up to +3.",
        f"+1 character XP per 5 {discipline.attribute.title()}, up to +3.",
        "+1 character XP per 3 trained ranks.",
    )
    result = []
    for branch in BRANCHES:
        for condition in CONDITIONS:
            for kind, name in enumerate(TITLES):
                i = len(result)
                result.append(Talent(identity(skill, i), skill, i, f"{discipline.title} · {name}",
                                     branch, condition, effects[kind],
                                     tuple(identity(skill, p) for p in _parents(i))))
    return tuple(result)


def lookup(node_id):
    if type(node_id) is not str or len(node_id) > 96:
        return None
    parts = node_id.split(":")
    if len(parts) != 4 or parts[2] not in SKILLS or not parts[3].isdecimal():
        return None
    i = int(parts[3])
    return tree(parts[2])[i] if i < SIZE and node_id == identity(parts[2], i) else None


def owned(state, node):
    return bool(getattr(state, "player_talent_tree", {}).get(node.skill, 0) & (1 << node.index))


def _unlocked(bits, index):
    return all(bits & (1 << i) for i in _parents(index))


def available(state, node):
    return not owned(state, node) and _unlocked(state.player_talent_tree.get(node.skill, 0), node.index)


def valid(skill, bits):
    if skill not in SKILLS or type(bits) is not int or not 0 < bits < (1 << SIZE):
        return False
    return all(_unlocked(bits, i) for i in range(bits.bit_length()) if bits & (1 << i))


def _groups(state):
    clock = GameClock(state.clock_minute)
    branches = [0, 1 if 6 <= clock.hour < 18 else 2, BRANCHES.index(clock.season.title())]
    if state.player_party:
        branches.append(7)
    health = 2 if state.player_wounds else 1
    food = 3 if state.player_metabolism["energy"] >= 500 else 4
    for branch in branches:
        for condition in (0, health, food):
            yield branch * 5 + condition


def active(state, node):
    return owned(state, node) and node.index // 6 in _groups(state)


def _counts(state, skill):
    bits = getattr(state, "player_talent_tree", {}).get(skill, 0)
    if not bits:
        return (0,) * 6
    # At most twelve applicable groups. No scan of all known disciplines.
    active_bits = sum(bits & (63 << (group * 6)) for group in _groups(state))
    return tuple((active_bits & mask).bit_count() for mask in _KIND_MASKS)


_KIND_MASKS = tuple(sum(1 << i for i in range(kind, SIZE, 6)) for kind in range(6))


def xp_bonus(state, skill):
    experience, study, _, insight, resolve, mastery = _counts(state, skill)
    if not (experience or study or insight or resolve or mastery):
        return 0
    rank = state.player_skills.get(skill, 0)
    attribute = state.player_attributes.get(SKILLS[skill].attribute, 5)
    converted = study + (insight if skill in LEGACY else 0) if rank >= 10 else 0
    return experience + converted + resolve * min(3, attribute // 5) + mastery * (rank // 3)


def study_bonus(state, skill):
    counts = _counts(state, skill)
    return counts[1] + (counts[3] if skill in LEGACY else 0)


def check_bonus(state, skill):
    return min(3, _counts(state, skill)[3])


def proficiency(state, skill):
    return min(3, _counts(state, skill)[2])


def effective(state, skill):
    """Keep rank advancement and profession prerequisites on earned ranks."""
    return getattr(state, "player_skills", {}).get(skill, 0) + proficiency(state, skill)
