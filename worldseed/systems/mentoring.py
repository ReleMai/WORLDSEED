"""In-person instruction. Offers are projections, only a lesson command grants progress."""
from dataclasses import dataclass, replace

from worldseed.systems.knowledge import OCCUPATION_KNOWLEDGE, PREREQUISITES, DISCOVERIES
from worldseed.systems.place_knowledge import willing, remember

# Early villagers without individual skill records can demonstrate the basics
# of their own trade. More advanced instruction needs actual skill and trust.
TRADE = {
    "merchant": "trading", "guard": "shield", "hunter": "hunting", "farmer": "farming",
    "miner": "mining", "healer": "medicine", "lumberjack": "woodcutting", "scholar": "scholarship",
    "fisher": "fishing", "herder": "naturalism", "priest": "persuasion", "cook": "survival",
    "carpenter": "crafting", "smith": "crafting", "baker": "crafting", "tanner": "crafting",
}
PRACTICE = {
    "trading": "Start with the price of one. Then quote the whole lot. Each unit you buy can make the next one scarcer.",
    "farming": "Work from the path inward. Leave enough room to reach each row when the crop comes in.",
    "mining": "Mark the way out before you strike the vein. One load is enough for the first trip.",
    "medicine": "Look at each wound before picking a treatment. A splint and a dressing do different jobs.",
    "shield": "Set your feet, then lift your guard. Watch how much stamina you have left for the next exchange.",
    "hunting": "Walk slowly and use cover. Mind the light on you as much as the distance to your quarry.",
    "crafting": "Lay out the materials first. Check which stock your pattern accepts before you start a batch.",
    "survival": "A full stomach buys time. Look over the last week of meals to see what you are missing.",
    "woodcutting": "Check your load before cutting. Leave a clear path from the tree to your store.",
    "stealth": "Cross open ground out of sight. A wall stops a glance, but a low table only helps.",
}


@dataclass(frozen=True)
class Lesson:
    key: str
    title: str
    detail: str
    minutes: int


def lessons(sim, npc):
    from .skill_catalog import SKILLS
    from . import npc_progression
    state = sim.state
    if npc.uid not in state.introduced_npcs or not npc.alive or npc.age < 16:
        return [], "Ask an adult you have met for a lesson."
    from .language import barrier
    if reason := barrier(state,npc):
        return [], reason
    from .talents import power
    if not willing(state,npc,power(state,"persuasion","willing")):
        return [], "I need to know I can trust you. Help with a request or come back when the watch has settled down."
    rel = npc.relationships.get("player", {})
    if rel.get("lesson_day", -1) == sim.clock.minute//1440:
        return [], "That is enough for today. Try it on your own, then come and see me tomorrow."
    trust = int(rel.get("trust", 0))
    result = []
    skills = dict(npc.skills)
    skill = TRADE.get(npc.occupation)
    if skill:
        skills.setdefault(skill,1)
    for skill,level in sorted(skills.items(),key=lambda pair: (-pair[1],pair[0])):
        level += npc_progression.proficiency(npc, skill)
        current = state.player_skills.get(skill, 0 if skill in SKILLS else None)
        if current is None or current >= min(level, 1 + max(0,trust+power(state,"persuasion","tutor"))//5, 10):
            continue
        detail = PRACTICE.get(skill, f"Watch how I use {skill} in my work. Repeat each step until you can do it without my help.")
        result.append(Lesson("skill:"+skill, f"{skill.title()}  ·  Level {current} to {current+1}",detail,15))
    known = set(state.player_knowledge)
    teachable = set(OCCUPATION_KNOWLEDGE.get(npc.occupation, ()))
    teachable.update(set(npc.knowledge) & set(DISCOVERIES))
    for fact in sorted(teachable-known):
        if PREREQUISITES.get(fact,set()) <= known:
            name = fact.split(":")[-1].replace("_"," ").title()
            result.append(Lesson("lore:"+fact,"Study "+name,
                                 f"I'll show you the principles of {name.lower()}. Record them in your journal.",20))
    # A worker can demonstrate a simple pattern from their profession. Select
    # from the same registered processes that supply the settlement economy.
    recipes = {}
    for process in sim.registry.settlement_processes.values():
        if process.occupation != npc.occupation:
            continue
        recipe = sim.registry.recipes.get(process.recipe_id)
        if not recipe or (recipe.knowledge and recipe.knowledge not in known):
            continue
        if recipe.difficulty > 1 + max(0,trust+power(state,"persuasion","recipe"))//6 or sim.crafting.recipe_is_discovered(recipe.id):
            continue
        recipes[recipe.id] = recipe
    limit = 2+power(state,"scholarship","patterns")
    for recipe in sorted(recipes.values(), key=lambda r:(r.difficulty,r.name,r.id))[:limit]:
        items = [sim.registry.items[i].name for i in sim.crafting.discovery_examples(recipe)
                 if i in sim.registry.items]
        station = sim.registry.structures.get(recipe.station)
        where = f" at the {station.name}" if station else ""
        detail = ("Bring "+", ".join(items)+". " if items else "") + f"Follow the pattern{where}. You can make it yourself under Crafting under Recipes."
        result.append(Lesson("recipe:"+recipe.id,"Recipe · "+recipe.name,detail,25))
    if state.player_talent_tree.get("scholarship"):
        saved = power(state,"scholarship","partner")*(trust>=20)
        saved += power(state,"scholarship","scholar")*(npc.occupation=="scholar")
        result = [replace(row,minutes=max(1,row.minutes-saved-power(state,"scholarship",row.key.partition(":")[0])))
                  for row in result]
    return result, ("Choose one lesson today. The time shown is spent practicing." if result else
                    "You know what I can show you for now. As we build trust I can share more. Ask about my work or try another trade.")


def teach(sim, command):
    state = sim.state
    npc = sim._conversation_target(command.npc_uid,notify=False)
    if command.actor != sim.player_id or npc is None or npc.uid not in state.discovered_npcs:
        return "Move closer to the teacher.", 0
    choices, message = lessons(sim,npc)
    lesson = next((row for row in choices if row.key == command.lesson),None)
    if not lesson:
        return message if not choices else "That lesson is no longer available.",0
    kind, subject = lesson.key.split(":",1)
    if kind == "skill":
        from .skills import award_rank
        award_rank(sim,subject)
    elif kind == "recipe":
        sim.crafting.record_recipe(subject)
    else:
        sim.crafting.learn(subject)
    npc.relationships.setdefault("player",{})["lesson_day"] = sim.clock.minute//1440
    if state.player_talent_tree.get("scholarship"):
        from .social_actions import adjust, power, award
        from .skills import practice
        for tag in ("trust","familiarity","affection","fear"):
            adjust(npc.relationships["player"],tag,power(state,"scholarship",tag)*(-1 if tag=="fear" else 1))
        state.player_literacy = min(100,state.player_literacy+power(state,"scholarship","literacy"))
        award(sim,power(state,"scholarship","xp_"+kind))
        if subject!="scholarship" and (effort:=power(state,"scholarship","effort")):
            practice(sim,"scholarship",effort=effort)
    reply = f"{lesson.detail}\n\nLearned · {lesson.title}"
    remember(state,npc,"lesson",lesson.title,reply,sim.clock.minute)
    return reply, lesson.minutes
