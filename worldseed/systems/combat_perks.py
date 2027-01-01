"""Tactical schools and the resolution shared by previews and actual attacks."""
from collections import Counter

from worldseed.core.rng import hash_u64
from . import arrows
from .combat_reactions import DEFENSE, exhaust, steps
from .combat_techniques import SCHOOLS
from .state import CreatureState


CONDITIONS = {
    "swing": "Swing", "thrust": "Thrust", "overhead": "Overhead blow",
    "controlled": "Nonlethal move", "hurt": "Against a wounded foe",
    "tired": "Below 35 stamina", "rush": "Against a rushing animal",
    "close": "Adjacent", "far": "At reach", "near": "Within 3 tiles",
    "long": "Beyond 3 tiles", "ammo": "With ammunition",
    "head": "Head or neck", "body": "Torso", "limb": "Limb",
}
EFFECTS = {
    "wind": "Exhaust the target by 2 per rank.",
    "stagger": "Stagger animals 1 turn per four ranks, starting at rank 1.",
    "tempo": "Recover 2 tactical timing units faster per rank.",
    "pain": "Inflict 1 more pain per rank.",
    "arrest": "Nonlethal knockout needs 2 less pain per rank.",
    "pierce": "Penetrate 1 extra armor per rank.",
    "aim": "Gain 1 point of accuracy per rank.",
    "cut": "Cutting and piercing hits bleed 1 more per three ranks, starting at rank 1.",
    "force": "Deal 1 extra damage per three ranks, starting at rank 1.",
    "thrift": "Spend 1 less stamina per four ranks, starting at rank 1.",
    "finish": "Below 25 enemy HP, deal 1 extra damage per two ranks, starting at rank 1.",
    "breath": "Recover 1 stamina per three ranks on hit, starting at rank 1. Net cost at least 1.",
    "feint": "Reduce enemy dodge by 2 per rank.",
    "focus": "Below 50 stamina, gain 2 accuracy per rank.",
    "break": "Stop an animal's charge and drain 2 stamina per rank from a rushing beast.",
    "disarm": "Knock a weapon from a resident's grip. Chance is 10% plus 5% per rank.",
    "push": "Lethal moves shove animals with 8 force plus rank. Push two tiles at rank 8.",
    "panic": "Raise animal panic by 5 per rank.",
    "damage_armor": "Against armor, deal 1 extra damage per two ranks, starting at rank 1.",
    "ease": "Recover 1 stamina per three ranks on miss, starting at rank 1. Net cost at least 1.",
    "stun": "Nonlethal head blows can stun from 4 damage. Add 2 chance points per rank.",
    "pace": "Within 3 tiles, recover 3 tactical timing units faster per rank.",
    "fatigue": "Offset 2 tactical timing units of exhaustion per rank.",
    "cover": "Ignore 2 points of soft cover per rank. Solid obstacles still stop shots.",
    "salvage": "Raise ammunition recovery by 3 percentage points per rank.",
    "hurt_foe": "Against a wounded foe, deal 1 extra damage per three ranks, starting at rank 1.",
}
# Round each ability separately. Learning a second technique should still
# grant its first step even if another branch already gives that effect.
STEP_SIZES = {"stagger": 4, "cut": 3, "force": 3, "thrift": 4, "finish": 2,
              "breath": 3, "damage_armor": 2, "ease": 3, "hurt_foe": 3}

TREES = dict(DEFENSE)
_PATHS = {}
_UNLOCKS = {}


def _school(key, rows):
    tree, paths, unlocks = [], [], []
    for branch, trigger, effects, titles, *special in rows:
        nodes, bindings = [], []
        move = titles.split("|")[0] if special else ""
        condition = move or CONDITIONS[trigger]
        stance = {"precision": "Precise · ", "power_attacks": "Aggressive · "}.get(key, "")
        for name, effect in zip(titles.split("|"), effects.split(), strict=True):
            tag = name.lower().replace(" ", "_").replace("-", "_")
            prefix = f"{stance}{condition} · "
            if move == name:
                unlocks.append((tag, name, special[0]))
                kind = "nonlethal" if special[0][-1] else special[0][1]
                prefix = f"Unlock {move} ({kind}). "
            nodes.append((name, prefix + EFFECTS[effect], tag))
            bindings.append((effect, tag))
        tree.append((branch, tuple(nodes)))
        paths.append((trigger, move, tuple(bindings)))
    TREES[key] = tuple(tree)
    _PATHS[key] = tuple(paths)
    _UNLOCKS[key] = tuple(unlocks)


for _key, _rows in SCHOOLS.items():
    _school(_key, _rows)


def extra_moves(state, weapon):
    from .fighting import Move, techniques
    from .talents import power
    for projectile in (False, True):
        if projectile and not (weapon and weapon.range > 1):
            continue
        key = next(techniques(weapon, projectile, "Normal"))
        for tag, name, profile in _UNLOCKS[key]:
            if projectile == (profile[0] == "shot") and power(state, key, tag):
                yield Move(name, *profile, projectile=projectile)


def effects(state, target, weapon, move, part, style, distance, stamina):
    """Capture pre-strike conditions before provoking, wounding or spending stamina."""
    from .fighting import techniques
    from .talents import power
    result = Counter()
    if not getattr(state, "player_talent_tree", {}):
        return arrows.effects(weapon) if move.projectile else result
    keys = list(techniques(weapon, move.projectile, style))
    if not move.projectile:
        keys.append("melee")
    triggers = {move.motion, "close" if distance <= 1 else "far", "near" if distance <= 3 else "long"}
    if part:
        triggers.add("head" if part in ("head", "neck") else "body" if part in ("torso","abdomen","chest") else "limb")
    if move.stun:
        triggers.add("controlled")
    if getattr(target, "wounds", ()):
        triggers.add("hurt")
    if stamina < 35:
        triggers.add("tired")
    if move.projectile and weapon.ammo_item:
        triggers.add("ammo")
    if isinstance(target, CreatureState) and target.behavior in ("charge", "pursue", "flank"):
        triggers.add("rush")
    for key in keys:
        if not state.player_talent_tree.get(key):
            continue
        for trigger, name, bindings in _PATHS[key]:
            if trigger in triggers or (name and name == move.name):
                for effect, tag in bindings:
                    if rank := power(state, key, tag):
                        result[effect] += steps(rank, STEP_SIZES.get(effect, 1))
    if "rush" not in triggers:
        result.pop("break", None)
    if "hurt" not in triggers:
        result.pop("hurt_foe", None)
    if move.projectile:
        result.update(arrows.effects(weapon))
    return result


def direct(state, target, weapon, mode, distance, stamina):
    """A free-aim attack uses the same passives, without aimed tactical moves."""
    if not target or not getattr(state, "player_talent_tree", {}):
        return arrows.effects(weapon) if mode == "shot" else Counter()
    from .fighting import Move
    motion = {"power": "overhead", "thrust": "thrust", "shot": "shot"}.get(mode, "swing")
    move = Move(mode, motion, weapon.damage_type if weapon else "blunt", 100, 0, 100, projectile=mode=="shot")
    style = "Aggressive" if mode == "power" else "Normal"
    return effects(state, target, weapon, move, None, style, distance, stamina)


def natural_armor(species, part):
    return min(14, species.mass_kg // 55) if part not in ("neck", "wings") else 0


def damage_bonus(mods, armor, hp):
    extra = mods["force"] + mods["hurt_foe"]
    if armor:
        extra += mods["damage_armor"]
    if hp < 25:
        extra += mods["finish"]
    return extra


def accuracy_bonus(mods, stamina):
    return mods["aim"] + (2 * mods["focus"] if stamina < 50 else 0)


def cover_penalty(mods, base):
    return max(0, base - 2 * mods["cover"])


def recovery(mods, weapon):
    return min(100, weapon.recovery_percent + 3 * mods["salvage"])


def refund(vitals, mods, paid, hit):
    amount = mods["breath" if hit else "ease"]
    vitals.stamina += min(max(0, paid - 1), amount)


def afflict(sim, target, mods, controlled):
    """Only surviving targets. Keep disarmed equipment in its owner's inventory."""
    if not mods:
        return ""
    target.pain = min(100, target.pain + mods["pain"])
    if drain := mods["wind"] + mods["break"]:
        exhaust(target, 2 * drain)
    if isinstance(target, CreatureState):
        target.panic = min(100, target.panic + 5 * mods["panic"])
        if mods["break"]:
            target.charge_momentum = 0
            target.charge_committed_until_turn = -1
            if target.behavior == "charge":
                target.behavior = "pursue"
        if mods["stagger"]:
            target.behavior = "staggered"
            target.staggered_until_turn = max(target.staggered_until_turn, sim.turn + mods["stagger"])
        if mods["push"] and not controlled:
            tiles = 1 + int(mods["push"] >= 8)
            for line in sim._push_creature_from(target, sim.player_pos, tiles, 8 + mods["push"]):
                sim._message(line)
    elif mods["disarm"] and target.equipment.get("hand"):
        from .fighting import npc_weapon
        if not npc_weapon(sim, target):
            return ""
        roll = hash_u64(sim.seed, "combat.disarm.v1", sim.turn, target.uid) % 100
        if roll < min(95, 10 + 5 * mods["disarm"]):
            del target.equipment["hand"]
            return " · disarmed"
    return ""
