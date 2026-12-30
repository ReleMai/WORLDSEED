"""First-hand testimony. Browsing possible questions never introduces a relative."""
from . import careers, social_actions


QUESTIONS = {
    "kin_parents": "Who raised you?",
    "kin_marriage": "Have you been married?",
    "kin_children": "Tell me about your children.",
    "kin_siblings": "Do you have siblings?",
    "kin_house": "What does your family do?",
    "kin_allies": "Which houses are you tied to?",
    "kin_roots": "What was your childhood like?",
    "kin_estate": "Did you inherit anything?",
    "kin_support": "Who helps in a hard season?",
}
PRIVATE = "I’d rather keep that to myself until we know each other better."


def willing(state, npc):
    rel = npc.relationships.get("player", {})
    trust = rel.get("trust", 0)
    return (trust >= 0 and rel.get("fear", 0) < 35 and
            (trust >= 8 - social_actions.power(state, "conversation", "family")
             or rel.get("familiarity", 0) >= 12 or rel.get("affection", 0) >= 25))


def relatives(npc):
    # A legacy save can have parent/spouse edges without social annotations.
    kin = dict(npc.kinship)
    kin.update((uid, "parent") for uid in npc.parents)
    kin.update((uid, "child") for uid in npc.children)
    kin.update((uid, "former_spouse") for uid in npc.marriages)
    if npc.spouse_uid:
        kin[npc.spouse_uid] = "partner"
    return kin


def _about(person):
    if not person.alive:
        return f"We lost {person.name} at {person.age}."
    if person.age < 16:
        return f"{person.name} is {person.age} now, still growing up."
    job = person.occupation.replace("_", " ") or "villager"
    trade = careers.trade_key(person.occupation)
    rank = careers.grade(person.skills.get(trade, 0)).lower() + " " if trade else ""
    return f"{person.name} works as {'an' if (rank or job)[0] in 'aeiou' else 'a'} {rank}{job}."


def _family_work(state, npc):
    home = state.households.get(npc.family_uid)
    members = [state.npcs[u] for u in home.member_uids if u in state.npcs] if home else [npc]
    trade = careers.specialty(members)
    if trade:
        role = trade.replace("_", " ")
        return f"We train our own. Most of us learn the {role}’s trade."
    return "We each find our own work. No single trade runs in the family."


def _testimony(state, npc, branch, people):
    if not people:
        return {
            "kin_parents": "I have no parents I can name for you.",
            "kin_marriage": "I haven’t been married.",
            "kin_siblings": "I don’t know of any brothers or sisters.",
            "kin_children": "I don’t have children.",
        }.get(branch, "There’s no one I can introduce you to just now.")
    # One person per reply. A second question can uncover the next branch.
    next_person = next((p for p in people if p.uid not in state.discovered_npcs), people[0])
    state.discovered_npcs = sorted(set(state.discovered_npcs) | {next_person.uid})
    relation = relatives(npc)[next_person.uid].replace("_", " ")
    if relation == "former spouse" and not next_person.alive:
        relation = "late spouse"
    verb = "is" if next_person.alive else "was"
    detail = _about(next_person)
    return f"{next_person.name} {verb} my {relation}. {detail}"


def answer(state, npc, topic, uid=""):
    if not willing(state, npc):
        return PRIVATE
    ties = relatives(npc)
    if topic == "kin_person":
        if uid not in ties or uid not in state.npcs or uid not in state.discovered_npcs:
            return "I don’t know who you mean."
        other = state.npcs[uid]
        if not other.alive:
            return _about(other) + " I still think of them."
        rel = npc.relationships.get(uid, {})
        feeling = ("I keep my distance." if rel.get("fear", 0) >= 35 or rel.get("trust", 0) < 0
                   else "I’d trust them with my last coin." if rel.get("trust", 0) >= 40
                   else "I hope you’ll get a chance to speak.")
        return _about(other) + " " + feeling
    if topic == "kin_house":
        return _family_work(state, npc)
    if topic == "kin_roots":
        # Authored backstories can contain private names. Only quote the
        # public kinds of upbringing and events created by FamilySystem.
        upbringing = {
            "farm household": "I grew up on a farm.",
            "craft household": "I grew up around a workshop.",
            "market household": "My people made their living in the market.",
            "religious household": "Faith shaped our days at home.",
            "frontier household": "My family lived on the frontier.",
        }.get(npc.backstory.get("upbringing"), "My earliest memories are of home.")
        memory = {
            "hard winter": "I still remember a winter when every meal had to stretch.",
            "successful harvest": "We once had a harvest we talked about all winter.",
            "local feud": "A feud taught me how long an argument can outlive its cause.",
            "long caravan visit": "A caravan stayed long enough for me to learn a few words.",
            "serious illness": "A serious illness changed the way I think about work.",
            "new workshop opening": "I remember the day a new workshop opened.",
        }.get(npc.backstory.get("formative_event"), "")
        return (upbringing + " " + memory).strip()
    if topic == "kin_allies":
        own = sorted(d.name for d in state.dynasties.values() if npc.uid in d.members)
        theirs = sorted(d.name for d in state.dynasties.values()
                        if npc.spouse_uid in d.members and d.name not in own)
        line = ("I belong to " + " and ".join(own) + ".") if own else "We hold no hereditary office."
        if theirs:
            return line + " My marriage connects us to " + " and ".join(theirs) + "."
        if npc.spouse_uid and (partner := state.npcs.get(npc.spouse_uid)):
            if npc.lineage_uid and partner.lineage_uid and partner.lineage_uid != npc.lineage_uid:
                return line + " Our marriage brought two families together."
        return line
    if topic in ("kin_estate", "kin_support"):
        kinds = {"inheritance"} if topic == "kin_estate" else {"kin_support", "kin_gift"}
        for event in reversed(npc.memories):
            if event.get("type") not in kinds:
                continue
            other = state.npcs.get(event.get("subject"))
            name = other.name if other and other.uid in state.discovered_npcs else "a relative"
            if event["type"] == "inheritance":
                return ("I inherited property" if event.get("titles") else "I inherited some copper") + f" from {name}."
            if event["type"] == "kin_gift":
                return f"I sent a little money to {name} when their household was struggling."
            return f"We got by with help from {name}. I owe them a good turn."
        return ("No inheritance comes to mind." if topic == "kin_estate" else
                "We haven’t exchanged help lately. We’re careful to leave enough to feed our own.")
    roles = {
        "family": ("partner", "child", "parent", "sibling"),
        "kin_marriage": ("partner", "former_spouse", "late_spouse"),
        "kin_children": ("child", "stepchild"),
        "kin_parents": ("parent", "stepparent"),
        "kin_siblings": ("sibling",),
    }[topic]
    people = [state.npcs[u] for role in roles for u in sorted(ties) if ties[u] == role and u in state.npcs]
    if topic == "family":
        people.sort(key=lambda p: not p.alive)
    return _testimony(state, npc, topic, people)
