"""Character advancement. Balances derive from earned XP and verified purchases."""
from dataclasses import dataclass
from math import isqrt

from . import talents
from .skill_catalog import ATTRIBUTES


@dataclass(frozen=True, slots=True)
class Progress:
    level: int
    xp: int
    needed: int
    talent_points: int
    attribute_points: int


def _progress(total, spent_talents=0, spent_attributes=0):
    # The first level costs 100, then 120, 140, ... Invert the cumulative
    # series in integers so large XP awards need no per-level replay.
    steps = (isqrt(81 + 4 * (total // 10)) - 9) // 2
    xp = total - 10 * steps * (steps + 9)
    # A milestone increases grants starting with the *next* level.
    tens, tail = divmod(steps + 1, 10)
    extra = 5 * tens * (tens - 1) + tens * tail
    return Progress(steps + 1, xp, 100 + 20 * steps,
                    2 * steps + extra - spent_talents,
                    steps + extra - spent_attributes)


def summary(state):
    return _progress(getattr(state, "player_experience", 0),
                     sum(bits.bit_count() for bits in getattr(state, "player_talent_tree", {}).values()),
                     sum(getattr(state, "player_attribute_spending", {}).values()))


def level_notice(before, after):
    """Report the grant for the entire action, even across several milestones."""
    if after <= before:
        return ""
    old, new = _progress(before), _progress(after)
    if new.level <= old.level:
        return ""
    talents_gained = new.talent_points - old.talent_points
    attributes_gained = new.attribute_points - old.attribute_points
    suffix = "" if attributes_gained == 1 else "s"
    return (f"Level up! Level {new.level} · +{talents_gained} talent points · "
            f"+{attributes_gained} attribute point{suffix}")


def announce(sim, before, *, preserve_result=False):
    from worldseed.core.events import GameEvent
    message = level_notice(before, sim.state.player_experience)
    if message:
        # Many command handlers return log[-1]. Keep the original result
        # and its XP annotation at that position.
        sim.log.insert(-1 if preserve_result else len(sim.log), GameEvent(sim.turn, message))
        del sim.log[:-150]


def earn(state, amount, skill=""):
    """For systems that own state directly, e.g. fishing, salvage and fieldcraft."""
    if type(amount) is not int or amount <= 0 or not hasattr(state, "player_experience"):
        return 0
    gain = amount
    state.player_experience += gain
    return gain


def award(sim, amount, skill=""):
    return earn(sim.state, amount, skill)


def spend(state, command, *, crafting=None):
    """Authority for all point costs. The UI supplies only an ID."""
    from worldseed.sim.commands import SpendTalentCommand, SpendAttributeCommand

    balance = summary(state)
    if isinstance(command, SpendAttributeCommand):
        if command.allocation:
            rows=command.allocation
            if (command.attribute or not isinstance(rows,tuple) or len(rows)>len(ATTRIBUTES)
                    or any(not isinstance(r,tuple) or len(r)!=2 or type(r[0]) is not str
                           or r[0] not in ATTRIBUTES or type(r[1]) is not int or r[1]<1 for r in rows)
                    or len(dict(rows))!=len(rows)):
                return "Invalid attribute allocation."
            if sum(q for _,q in rows)>balance.attribute_points:
                return "Not enough attribute points."
            if any(state.player_attributes.get(key,5)+q>20 for key,q in rows):
                return "An attribute would exceed 20."
            for key,q in rows:
                state.player_attributes[key]=state.player_attributes.get(key,5)+q
                spent=state.player_attribute_spending
                spent[key]=spent.get(key,0)+q
            return "Attributes applied · "+", ".join(f"{ATTRIBUTES[k][0]} +{q}" for k,q in rows)
        key = command.attribute
        if type(key) is not str or key not in ATTRIBUTES:
            return "Unknown attribute."
        if balance.attribute_points < 1:
            return "No attribute points available."
        value = state.player_attributes.get(key, 5)
        if value >= 20:
            return "This attribute is at its limit."
        state.player_attributes[key] = value + 1
        spent = state.player_attribute_spending
        spent[key] = spent.get(key, 0) + 1
        return f"{ATTRIBUTES[key][0]} rises to {value + 1}."
    if isinstance(command, SpendTalentCommand):
        node = talents.lookup(command.talent_id)
        if not node:
            return "Unknown talent."
        if talents.owned(state, node):
            return "Already learned."
        if balance.talent_points < 1:
            return "No talent points available."
        if not talents.available(state, node):
            return "Learn the preceding talent first."
        tree = state.player_talent_tree
        tree[node.skill] = tree.get(node.skill, 0) | (1 << node.index)
        if node.rank == 1 and crafting is not None:
            from .workshop_perks import teach
            teach(crafting, node)
        return f"Learned {node.title} · rank {node.rank}."
    raise TypeError("Unknown advancement command")


def validate(raw):
    total = raw.get("player_experience", 0)
    tree = raw.get("player_talent_tree", {})
    spent = raw.get("player_attribute_spending", {})
    attributes = raw.get("player_attributes", {})
    if type(total) is not int or total < 0:
        return ["invalid player experience"]
    if (not isinstance(spent, dict) or not isinstance(attributes, dict)
            or any(key not in ATTRIBUTES or type(n) is not int or n <= 0
                   or type(attributes.get(key)) is not int or n > attributes[key]
                   for key, n in spent.items())):
        return ["invalid player attribute spending"]
    version = raw.get("player_talent_version", 1)
    if type(version) is not int or version not in (1,talents.VERSION):
        return ["invalid player talent version"]
    if not isinstance(tree, dict) or not all(talents.valid(key, bits, version) for key, bits in tree.items()):
        return ["invalid player talent tree"]
    balance = _progress(total, sum(bits.bit_count() for bits in tree.values()), sum(spent.values()))
    if min(balance.attribute_points, balance.talent_points) < 0:
        return ["unearned player advancement points"]
    return []
