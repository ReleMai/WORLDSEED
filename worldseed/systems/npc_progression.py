"""Read a resident's specialization from their job, learned forms and trade ranks."""
from .skill_catalog import SKILLS
from .talents import identity

# Occupations without a matching player-facing key, including the combat classes.
SPECIALTIES = {
    "guard": "melee", "soldier": "melee", "mercenary": "melee", "combat_master": "melee",
    "merchant": "trading", "priest": "persuasion", "child": "conversation",
    "gatherer": "foraging", "fisher": "fishing", "herder": "husbandry",
}
FORM_SKILLS = {
    "fist": "unarmed", "sword": "swords", "knife": "knives", "axe": "axes",
    "spear": "spears", "club": "clubs", "pick": "war_picks", "bow": "archery",
    "sling": "slings", "crossbow": "marksmanship",
}


def discipline(npc):
    from .professions import SettlementProfessionSystem
    role = npc.occupation
    if role in SPECIALTIES:
        return SPECIALTIES[role]
    trade = SettlementProfessionSystem.SKILLS.get(role)
    if trade and trade[0] in SKILLS:
        return trade[0]
    return max((key for key in npc.skills if key in SKILLS),
               key=lambda key: (npc.skills[key], key), default="survival")


def level(npc):
    # A promotion already spends accumulated skill XP. Only post-mastery
    # surplus counts separately, so crossing a training threshold never costs levels.
    experience = sum(max(0, rank) + (npc.skill_xp.get(key, 0) // 400 if rank >= 10 else 0)
                     for key, rank in npc.skills.items())
    return 1 + max(0, npc.age - 18) // 5 + experience + sum(
        form["rank"] for form in npc.combat_forms.values())


def talents(npc):
    """Assign the same Foundations IDs without saving a duplicate build per NPC."""
    skill = discipline(npc)
    rank = level(npc)
    nodes = [identity(skill, 0)]
    if rank >= 2:
        nodes.append(identity(skill, 1))
    if rank >= 3:
        nodes.append(identity(skill, 2))
    for kind in sorted(npc.combat_forms):
        key = FORM_SKILLS.get(kind)
        if key and key != skill:
            nodes.extend((identity(key, 0), identity(key, 2)))
    return tuple(dict.fromkeys(nodes))


def _player_skill(skill):
    # Fishers keep fishcraft on their occupation ledger.
    return "fishing" if skill == "fishcraft" else skill


def proficiency(npc, skill):
    if not hasattr(npc, "combat_forms"):
        return 0
    if discipline(npc) == _player_skill(skill):
        return int(level(npc) >= 3)
    return int(any(FORM_SKILLS.get(k) == skill for k in npc.combat_forms))


def training(npc, skill, amount):
    """Professional experience and study nodes accelerate only the matching trade."""
    if amount <= 0 or discipline(npc) != _player_skill(skill):
        return amount
    return amount + 1 + int(level(npc) >= 2)
