"""Discipline abilities. Each star owns a twelve-step upgrade track.

The first twenty bits identify abilities. The remaining eleven layers each
give one additional rank for a specific ability. Preserve both orders on disk.
"""
from dataclasses import dataclass
from functools import lru_cache

from .skill_catalog import SKILLS, ATTRIBUTES
from .talent_routes import FORKS, shape

LEGACY = frozenset(("swimming","fishing","salvaging","butchery","field_dressing"))
VERSION = 2
STARS = 20
RANKS = 12
SIZE = STARS * RANKS
TRACK = sum(1 << (i * STARS) for i in range(RANKS))
SOCIAL = frozenset(("linguistics","translation","reading","scholarship","arcana"))
FIELD = frozenset(("construction","salvaging","mining","survival","athletics","stealth",
                   "swimming","naturalism","foraging","woodcutting","farming","hunting",
                   "field_dressing","butchery","fishing","medicine"))


@dataclass(frozen=True, slots=True)
class Talent:
    id: str
    skill: str
    index: int
    title: str
    branch: str
    tag: str
    effect: str
    requires: tuple[str, ...]
    attribute: str = ""

    @property
    def rank(self):
        return 1 + self.index // STARS


def identity(key, index):
    return f"core:talent:{key}:{index}"


def branches(key):
    group = SKILLS[key].group
    if key == "stealing":
        from .rummage import TREE
        return TREE
    if key == "lockpicking":
        from .lockpicking import TREE
        return TREE
    if key == "stealth":
        from .body_perks import TREES
    elif group == "Combat":
        from .combat_perks import TREES
    elif group == "Social" or key in SOCIAL:
        from .social_perks import TREES
    elif key in FIELD:
        from .field_perks import TREES
    else:
        from .workshop_perks import TREES
    return TREES[key]


@lru_cache(maxsize=len(SKILLS))
def slots(key):
    rows = branches(key)
    tags = {tag: i*5+j for i,(_,path) in enumerate(rows) for j,(_,_,tag) in enumerate(path)}
    if len(rows)!=4 or any(len(path)!=5 for _,path in rows) or len(tags)!=STARS:
        raise ValueError(f"Invalid ability layout in {key}")
    return tags


def power(state, skill, tag):
    bits = getattr(state,"player_talent_tree",{}).get(skill,0)
    if not bits:
        return 0
    slot = slots(skill).get(tag)
    return 0 if slot is None else ((bits >> slot) & TRACK).bit_count()


# A branch starts with a technique, forks into two techniques, and converges
# at the capstone. Further ranks only depend on the same star's previous rank.
def parents(index, skill):
    if index >= STARS:
        return (index-STARS,)
    branch, step = divmod(index,5)
    return tuple(branch*5+j for j in FORKS[shape(skill,branch)][step])


@lru_cache(maxsize=len(SKILLS))
def attributes(skill):
    item = SKILLS[skill]
    if skill == 'stealth':
        return ('agility','perception','endurance','insight')
    if skill == 'stealing':
        return ('strength','dexterity','perception','focus')
    if skill == 'lockpicking':
        return ('dexterity','insight','focus','perception')
    related = {
        'Combat': ('agility','strength','focus','endurance'),
        'Social': ('charisma','insight','will','memory'),
        'Study': ('intellect','memory','focus','creativity'),
        'Outdoors': ('perception','endurance','strength','insight'),
        'Hunt & fish': ('perception','dexterity','insight','focus'),
        'Medicine': ('intellect','insight','dexterity','memory'),
        'Food & drink': ('insight','creativity','memory','perception'),
        'Metalwork': ('strength','endurance','dexterity','focus'),
        'Stone & clay': ('strength','focus','creativity','endurance'),
    }.get(item.group,('creativity','dexterity','focus','intellect'))
    return tuple(dict.fromkeys((item.attribute,*related)))[:4]


def attribute_bonus(state, key):
    total = 0
    for skill,bits in getattr(state,'player_talent_tree',{}).items():
        if bits & 0x84210:
            for i, attr in enumerate(attributes(skill)):
                if key == attr and bits & (1 << (i*5+4)):
                    total += 1
                    if total == 3:
                        return total
    return total


@lru_cache(maxsize=12)
def tree(skill):
    slots(skill)
    rows = branches(skill)
    result = []
    for i in range(SIZE):
        rank,slot = divmod(i, STARS)
        group,pos = divmod(slot,5)
        branch,path = rows[group]
        title,description,tag = path[pos]
        attr = attributes(skill)[group] if not rank and pos == 4 else ""
        effect = description.replace("{rank}",str(rank+1))
        if attr:
            effect += f" +1 {ATTRIBUTES[attr][0]} (talent limit +3)."
        result.append(Talent(identity(skill,i),skill,i,title,branch,tag,effect,
                             tuple(identity(skill,p) for p in parents(i,skill)),attr))
    return tuple(result)


def lookup(node_id):
    if type(node_id) is not str or len(node_id)>96:
        return None
    parts = node_id.split(":")
    if len(parts)!=4 or parts[2] not in SKILLS or not parts[3].isdecimal():
        return None
    i = int(parts[3])
    return tree(parts[2])[i] if i<SIZE and node_id == identity(parts[2],i) else None


def owned(state, node):
    return bool(getattr(state,"player_talent_tree",{}).get(node.skill,0) & (1 << node.index))


def available(state, node):
    bits = state.player_talent_tree.get(node.skill,0)
    return not owned(state,node) and all(bits & (1<<p) for p in parents(node.index,node.skill))


def _legacy_parents(index):
    # Dev93 masks are checked before refund, never reinterpreted as new powers.
    group,kind = divmod(index,6)
    if kind:
        return tuple(group*6+p for p in ((),(0,),(0,),(1,),(2,),(3,4))[kind])
    return (group//5*30,) if group%5 else (0,) if group else ()


def valid(skill, bits, version=VERSION):
    if skill not in SKILLS or type(bits) is not int or not 0<bits<1<<SIZE:
        return False
    def edges(i):
        return parents(i,skill) if version == VERSION else _legacy_parents(i)
    return all(bits & (1<<p) for i in range(bits.bit_length()) if bits & (1<<i) for p in edges(i))


def effective(state, skill):
    """Learned techniques modify their own actions, never the base rank."""
    return getattr(state,"player_skills",{}).get(skill,0)
