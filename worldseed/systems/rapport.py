"""Reactions to deliberate remarks. The existing conversation budget owns gains."""
from . import skills
from .dialogue import DialogueOption, DialogueSystem
from .town_directions import script

_MISSED = "That moment has passed."

LINES = {
    "listen": "What’s weighing on you? I’ll listen.",
    "respect": "Your work here matters. Thank you.",
    "space": "You seem tired. I’ll keep this short.",
    "jest": "If yawning paid, we’d both be rich.",
    "boast": "I could do your job in half the time.",
    "pry": "What’s your household hiding?",
    "apology": "I was out of line. I’m sorry.",
    **{key:row["label"] for key,row in script()["care"]["choices"].items()},
}


def scores(npc):
    rel = npc.relationships.get("player", {})
    return tuple(rel.get(key,0) for key in ("trust", "affection", "familiarity"))


def changes(npc, before):
    fields = ("Trust","Affection","Familiarity")
    return "".join(f"  ·  {name} {new-old:+d}" for name,new,old in zip(fields,scores(npc),before)
                   if old != new)


def standing(sim, npc):
    from .kin_talk import willing
    trust, affection, familiarity = scores(npc)
    lines = [f"Trust {trust} · Affection {affection} · Familiarity {familiarity}"]
    rel = npc.relationships.get("player", {})
    if rel.get("fear", 0) >= 35:
        lines.append("They’re frightened. Give them some space.")
    elif willing(sim.state,npc):
        lines.append("They trust you enough to discuss their family.")
    else:
        lines.append("Listening can build enough trust to ask about family.")
    if rel.get("dialogue_positive_bucket", -1) == sim.clock.minute//180:
        lines.append(next_turn(sim.clock.minute))
    else:
        lines.append("One kind remark can help every three hours. A needed gift helps more.")
    return "\n".join(lines)


def next_turn(minute):
    hour = (minute//180 + 1)*3 % 24
    return f"Kind words can help again at {hour:02d}:00."


def choices(npc, minute):
    rel = npc.relationships.get("player", {})
    rows = ["listen"]
    strained = rel.get("trust", 0) < 0 or rel.get("affection", 0) < 0
    if strained and rel.get("dialogue_positive_bucket", -1) != minute//180:
        rows.append("apology")
    if npc.rest >= 45 or npc.pain >= 20 or rel.get("fear", 0) >= 35:
        rows.append("space")
    if rel.get("fear",0)<35:
        if npc.hp<80 or npc.pain>=20:
            rows.extend(("pain","company"))
        if npc.rest>=55:
            rows.append("tired")
        if npc.hunger>=45:
            rows.append("hungry")
        if npc.thirst>=45:
            rows.append("thirsty")
    if npc.age >= 18 and npc.occupation not in ("unemployed", ""):
        rows.append("respect")
    rows.append("jest")
    if "respect" in rows:
        rows.append("boast")
    if npc.age >= 18:
        rows.append("pry")
    return [(key, LINES[key]) for key in rows]


def reaction(npc, key, rel, *, repeated=False):
    """Reply, trust, affection. No new possessions, work orders or family reports."""
    close = rel.get("trust", 0) >= 8 or rel.get("affection", 0) >= 10
    afraid = rel.get("fear", 0) >= 35
    busy = npc.rest >= 55 or npc.hunger >= 55 or npc.pain >= 20 or npc.thirst >= 55
    private = any(t in npc.traits for t in ("suspicious", "secretive", "paranoid"))
    if key == "apology":
        return "I heard you. I’ll be watching what you do next.", 3, 1
    if key == "space":
        return ("Please give me room. Thank you for asking." if afraid
                else "I’ve little strength left. I appreciate the thought."), 2, 2
    if afraid:
        return "I asked you to give me room. Please stop.", -2, -1
    if row := script()["care"]["choices"].get(key):
        voices = script().get("voices", {}).get("choices", {})
        speaker = voices.get("again" if repeated else npc.occupation)
        if speaker:
            row = speaker["choices"].get(key, row)
        return row["text"], 3, 3
    if key == "pry":
        return ("Leave my family out of this." if private else "That’s a cruel thing to ask."), -4, -2
    if key == "listen":
        if npc.hp < 80 or npc.pain >= 20:
            return "It hurts to keep going. I could use a healer.", 3, 2
        if npc.thirst >= 45:
            return "I’ve been looking for clean water. Have you any to spare?", 3, 2
        if npc.hunger >= 45:
            return "I’m hungry. A little bread would go a long way.", 3, 2
        if npc.rest >= 55:
            return "I need sleep. Just saying it aloud helps.", 3, 2
        if npc.occupation == "unemployed":
            return "I’m between jobs. I’ll try the boards again today.", 3, 1
        if private and not close:
            return "I’ll keep my troubles to myself. Thanks for letting me choose.", 1, 0
        return "Nothing urgent today. I’m glad you took a moment for me.", 2, 1
    if key == "respect":
        if private and not close:
            return "You barely know me. What are you after?", -1, -1
        job = npc.occupation.replace("_", " ")
        return f"People rarely stop to thank a {job}. I’ll remember that.", 2, 3
    if key == "jest":
        if busy:
            return "I’m in no mood to be laughed at.", -1, -3
        if private and not close:
            return "Save that sort of talk for your friends.", -1, -1
        return "Then I’m buying supper! You can take the next round.", 1, 3
    if close and not busy:
        return "Half the time? I’d pay to see that. Bring your own tools!", 0, 2
    return "You think so little of my work? Do it yourself, then.", -3, -2


def exchange(sim, npc, key):
    if key not in dict(choices(npc, sim.clock.minute)):
        return _MISSED
    rel = npc.relationships.get("player", {})
    # The social budget is shared across topics. Only an actual earlier
    # offer to this speaker in this window should sound like a repeat.
    repeated = key in script()["care"]["choices"] and any(
        note["speaker"] == npc.uid and note["topic"] == "rapport:" + key
        and note["minute"]//180 == sim.clock.minute//180 and note["reply"] != _MISSED
        for note in reversed(sim.state.conversation_notes))
    speech, trust, affection = reaction(npc, key, rel, repeated=repeated)
    from .moodlets import active, bonus, company, remember
    from worldseed.entities.components import Vitals
    v = sim.entities.try_get(sim.player_id,Vitals)
    if v and trust>0 and not repeated:
        from .pack_load import current
        charm = bonus(active(sim.state,v,sim.clock.minute,load=current(sim)),"charm")+bonus(company(npc,sim.clock.minute),"charm")
        if charm <= -5:
            return "Perhaps another time. You look like you need a break."
        if charm>=6:
            trust += 1
    option = DialogueOption(key, LINES[key], speech, trust_delta=trust, affection_delta=affection,
                            familiarity_delta=4 if trust > 0 else 0, effect_id="remark."+key)
    before = scores(npc)
    if not DialogueSystem(sim.state, sim.seed).apply_option(npc, option, sim.clock.minute):
        return speech + "  ·  No further change. " + (next_turn(sim.clock.minute) if trust > 0 else "")
    if any(new>old for new,old in zip(scores(npc),before)):
        skills.practice(sim, "conversation", 3)
        remember(sim.state,"chat",sim.clock.minute)
        rel=npc.relationships.setdefault("player",{})
        rel["good_until"]=sim.clock.minute+90
        if affection>0 and rel.get("affection",0)>=15 and npc.age>=18:
            remember(sim.state,"fond",sim.clock.minute)
    return speech + changes(npc,before)
