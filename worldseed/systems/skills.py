"""Practice, advancement and deterministic player checks for committed actions."""
from __future__ import annotations

from worldseed.core.rng import hash_u64
from worldseed.entities.components import Vitals
from .skill_catalog import ATTRIBUTES, SKILLS, SPECIALTIES

# Keep the historical ledgers, perk gates and processing thresholds intact.
LEGACY = frozenset(("swimming", "fishing", "salvaging", "butchery", "field_dressing"))
MAX_RANK = 10
HISTORY = 18
DRILL_MINUTES = 30
DRILL_COST = 6
DRILL_LIMIT = 2


def threshold(key, rank):
    if key == "swimming":
        return 20 + 10 * rank
    if key in ("salvaging", "fishing"):
        return 24 + 14 * rank
    if key in ("butchery", "field_dressing"):
        return 30 + 15 * rank
    return 18 + 8 * rank


def points(state, key):
    if key in ("butchery", "field_dressing"):
        return state.player_processing_xp.get(key, 0)
    if key in LEGACY:
        return getattr(state, "player_" + key + "_xp", 0)
    return state.player_skill_xp.get(key, 0)


def score(sim, key):
    read = getattr(sim, "player_attribute", None)
    if callable(read):
        return read(key)
    return getattr(sim.state, "player_attributes", {}).get(key, 5)


def bonus(sim, key):
    """A high governing attribute extends trained proficiency by up to two."""
    rank = getattr(sim.state, "player_skills", {}).get(key, 0)
    if not rank or key not in SKILLS:
        return 0
    return min(12, rank + max(0, score(sim, SKILLS[key].attribute)-5)//2)


def language_bonus(sim):
    apt = sum(max(0, score(sim,k)-5) for k in ("memory","intellect"))
    return min(60, apt + 2*bonus(sim,"linguistics") + bonus(sim,"reading")
               + bonus(sim,"translation") + bonus(sim,"writing")//2 + bonus(sim,"scholarship")//2)


def check(sim, key, difficulty, context=""):
    """An independent d20 draw. Call before committing practice for the same action."""
    state = sim.state
    attempt = getattr(state, "player_skill_checks", {}).get(key, 0)
    natural = 1 + hash_u64(getattr(sim, "seed", b""), "skill.check.v1", key, attempt,
                           getattr(state, "clock_minute", 0), context) % 20
    mod = score(sim, SKILLS[key].attribute) - 5 + getattr(state, "player_skills", {}).get(key, 0)
    return natural, mod, natural + mod >= difficulty


def lessons(key):
    """The basics, then intermediate and expert work. Other discovery paths remain open."""
    return tuple(zip((1, 4, 7), SKILLS[key].patterns))


def _advance(sim, key, rank):
    state = sim.state
    state.player_skills[key] = rank
    attr = SKILLS[key].attribute
    base = state.player_attributes.get(attr, 5)
    notes = [f"{SKILLS[key].title} reaches rank {rank}."]
    if base < MAX_RANK:
        count = state.player_attribute_xp.get(attr, 0) + 1
        if count >= base:
            count = 0
            state.player_attributes[attr] = base + 1
            notes.append(f"{ATTRIBUTES[attr][0]} rises to {base+1}.")
        state.player_attribute_xp[attr] = count
    for required, rid in lessons(key):
        if rank != required or not hasattr(sim, "crafting"):
            continue
        recipe = sim.registry.recipes.get(rid)
        if not recipe:
            continue
        if recipe.knowledge:
            sim.crafting.learn(recipe.knowledge)
        if rid not in state.player_discovered_recipes:
            sim.crafting.record_recipe(rid)
            notes.append("Learned " + recipe.name + ".")
    return " ".join(notes)


def award_rank(sim, key):
    """Grant a taught rank once. Keep existing progress toward the next rank."""
    state = sim.state
    level = state.player_skills.get(key, 0)
    if level >= MAX_RANK:
        return ""
    if key not in SKILLS or key in LEGACY or not hasattr(state, "player_skill_xp"):
        state.player_skills[key] = level + 1
        return ""
    if level + 1 == MAX_RANK:
        state.player_skill_xp.pop(key, None)
    return _advance(sim, key, level + 1)


def practice(sim, key, effort=1):
    """One committed exercise. Skill-specific legacy systems still award their own XP."""
    state = sim.state
    if (not hasattr(state,"player_skill_xp") or key not in SKILLS or key in LEGACY
            or type(effort) is not int or effort <= 0):
        return ""
    rank = state.player_skills.get(key, 0)
    if rank >= MAX_RANK:
        return ""
    target = 12 + rank
    die, mod, success = check(sim, key, target)
    gain = min(12, effort) + int(success) + int(die == 20)
    state.player_skill_checks[key] = state.player_skill_checks.get(key, 0) + 1
    xp = points(state, key) + gain
    message = ""
    if xp >= threshold(key, rank):
        xp -= threshold(key, rank)
        message = _advance(sim, key, rank+1)
    state.player_skill_xp[key] = xp if rank+1 < MAX_RANK or not message else 0
    log = state.player_skill_log
    log.append(dict(key=key, die=die, mod=mod, target=target, gain=gain,
                    minute=state.clock_minute, rank=rank+int(bool(message))))
    del log[:-HISTORY]
    if message and callable(getattr(sim,"_message",None)):
        sim._message(message)
    return message


def drill(sim, cmd):
    """Beginner drills give practice only. They never produce items or bypass combat."""
    key = cmd.skill
    if (type(cmd.actor) is not int or cmd.actor != sim.player_id or type(key) is not str
            or key not in SKILLS or key in LEGACY):
        return 0, "Learn this skill through its field activity."
    if sim.state.player_skills.get(key,0) >= DRILL_LIMIT:
        return 0, "Continue by using this skill in the field."
    vitals = sim.entities.get(sim.player_id, Vitals)
    if vitals.hp <= 0 or vitals.stamina < DRILL_COST:
        return 0, "Rest before practicing."
    vitals.stamina -= DRILL_COST
    note = practice(sim, key, 5)
    gain = sim.state.player_skill_log[-1]["gain"]
    return DRILL_MINUTES, "" if note else f"{SKILLS[key].title} practice · +{gain} XP."


def recipe_skills(recipe):
    """Several techniques can contribute to one pattern without earning twice."""
    keys = SPECIALTIES.get(recipe.id, ())
    if getattr(recipe,"station",None) == "core:forge":
        keys = (*keys, "smithing")
    if getattr(recipe,"category",None) == "scholarship":
        keys = (*keys, "scholarship")
    return tuple(dict.fromkeys((*keys, getattr(recipe,"skill","crafting"))))


def recipe_bonus(sim, recipe):
    """Apply only specialties beyond the skill already used by the recipe."""
    if not hasattr(sim, "state") or not hasattr(recipe, "id"):
        return 0
    best = max((bonus(sim,k) for k in recipe_skills(recipe) if k != getattr(recipe,"skill","crafting")),default=0)
    return min(30, 3*best)


def finish_recipe(sim, recipe, batches):
    for key in recipe_skills(recipe):
        practice(sim, key, batches * (3 + min(4, max(0,getattr(recipe,"difficulty",0)))))


def validate(raw):
    issues = []
    levels = raw.get("player_skills", {})
    attrs = raw.get("player_attributes", {})
    if not isinstance(levels,dict) or not isinstance(attrs,dict):
        return ["invalid player ranks or attributes"]
    for key, value in levels.items():
        if key in SKILLS and (type(value) is not int or not 0 <= value <= 20):
            return ["invalid player skill rank"]
    for key, value in attrs.items():
        if key in ATTRIBUTES and (type(value) is not int or not 0 <= value <= 20):
            return ["invalid player attribute"]
    for field, keys, limit in (
        ("player_skill_xp",SKILLS,lambda k: threshold(k,levels.get(k,0))),
        ("player_skill_checks",SKILLS,lambda k: 2**63),
        ("player_attribute_xp",ATTRIBUTES,lambda k: 10),
    ):
        values = raw.get(field,{})
        if not isinstance(values,dict) or any(
                k not in keys or k in LEGACY or type(n) is not int or not 0 <= n < limit(k)
                for k,n in values.items()):
            issues.append("invalid "+field)
    history = raw.get("player_skill_log",[])
    bounds = {"die":(1,20),"mod":(-5,30),"gain":(1,14),"target":(12,21),"rank":(0,10),"minute":(0,2**63)}
    if (not isinstance(history,list) or len(history)>HISTORY or any(
            not isinstance(row,dict) or set(row) != set(bounds)|{"key"} or
            not isinstance(row.get("key"),str) or row["key"] not in SKILLS or
            any(type(row.get(k)) is not int or not lo<=row[k]<=hi for k,(lo,hi) in bounds.items())
            for row in history)):
        issues.append("invalid player skill history")
    return issues
