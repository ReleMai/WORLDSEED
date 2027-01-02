"""Links from spoken answers into the shared authored dialogue and local testimony."""
from worldseed.entities.components import Vitals
from worldseed.sim.commands import ConverseCommand
from worldseed.systems import conversation, kin_talk, language
from worldseed.systems.dialogue import DialogueSystem
from worldseed.systems.dialogue_context import build_dialogue_facts
from worldseed.systems.dialogue_tree import load_dialogue_tree
from .session import RouteState


# Every root of the authored tree has a way in from a short everyday question.
# Cross-topic links on the left use the same commands as the original question.
BRIDGES = {
    "place": (("surroundings", "market"), ("area.settlement", "area.terrain", "knowledge.towns")),
    "market": (("market_news", "guild"), ("economy", "economy.exchange")),
    "roads": (("conditions",), ("area.roads", "knowledge.towns")),
    "conditions": (("surroundings",), ("area.dangers", "area.shelter", "knowledge.survival")),
    "animals": ((), ("knowledge.animals", "knowledge.lore")),
    "plants": (("field_rules",), ("knowledge.plants", "work.professions.fields")),
    "resources": (("supply",), ("knowledge.resources", "knowledge.craft")),
    "well": (("help",), ("personal.wellbeing", "health", "needs", "relations.listen")),
    "work": (("shift", "supply", "guild"), ("work", "knowledge.skills", "knowledge.learning")),
    "origin": (("native_tongue", "family"), ("personal.history", "knowledge.towns")),
    "native_tongue": (("origin", "place"), ("knowledge.learning", "knowledge.lore")),
    "expertise": (("work", "supply"), ("knowledge.skills", "knowledge.craft")),
    "allegiance": (("bond", "guild"), ("relations.trust", "relations.reputation")),
    "bond": ((), ("relations.trust", "relations.confidence", "relations.affection", "personal.temperament")),
    "flatter": (("bond",), ("relations.reputation", "personal.boundaries")),
    "bluff": (("bond",), ("crime", "relations.trust")),
    "family": (tuple(kin_talk.QUESTIONS), ("personal.family", "personal.history")),
    "home": (("family",), ("crime.property", "needs.shelter")),
    "market_news": (("guild", "supply"), ("economy.prices", "needs.food")),
    "jobs": (("shift",), ("economy.labor", "work.wages")),
    "chart": (("roads",), ("area.roads",)),
    "guild": (("market_news",), ("economy.labor", "economy.exchange")),
    "shift": (("supply",), ("work.wages", "health.fatigue")),
    "supply": ((), ("work.supply", "knowledge.craft")),
    "field_rules": ((), ("work.professions.fields", "crime.property")),
    "surroundings": (("conditions",), ("area.dangers", "area.terrain")),
    "help": ((), ("health", "needs")),
}


def topic_title(subject,links):
    return {
        "work":"Ask about shifts, pay and supplies",
        "family":"Ask about their relatives",
        "roads":"Ask about routes and crossings",
        "conditions":"Ask about shelter and travel",
        "market_news":"Ask about suppliers and prices",
        "place":"Ask about the town and market",
        "plants":"Ask about growing and harvesting",
        "shift":"Ask about wages and working hours",
        "market":"Ask about merchants and prices",
    }.get(subject, f"{links[0][1]}  (+{len(links)-1})")


def practical_links(sim, npc, subject):
    """Everyday answers first. Leave general essays in the linked topic browser."""
    if subject == "guild" and not language.barrier(sim.state,npc,"place"):
        return [("locate:market", "Show me the market on my map.")]
    direct = links(sim, npc, subject)
    topical = {
        "story:area.roads", "story:area.shelter", "story:knowledge.survival",
        "story:knowledge.craft", "story:work.professions.fields", "story:crime.property",
        "story:economy.prices", "story:work.wages", "story:work.supply", "story:health.fatigue",
    }
    useful = []
    for key, text in direct:
        if key.startswith("story:") and key not in topical:
            continue
        if key == "ask:help" and (npc.hp >= 80 and npc.pain < 20 and npc.hunger < 45
                                  and npc.thirst < 45 and npc.rest < 55):
            continue
        if key == "ask:supply" and npc.occupation == "unemployed":
            continue
        useful.append((key,text))
    return useful


def links(sim, npc, subject):
    state = sim.state
    if (npc.uid not in state.discovered_npcs or npc.uid not in state.introduced_npcs
            or language.barrier(state, npc)):
        return []
    if subject.startswith("kin_"):
        subject = "family"
    if subject not in BRIDGES:
        return []
    direct, topics = BRIDGES[subject]
    if subject == "family" and not kin_talk.willing(state, npc):
        direct, topics = (), ("personal.boundaries", "relations.trust")
    rows = [("ask:" + key, conversation.QUESTIONS[key]) for key in direct]
    if subject == "family" and direct:
        rows[:0] = [("relative:" + uid, f"How is {state.npcs[uid].name}?")
                    for uid in sorted(kin_talk.relatives(npc))
                    if uid in state.discovered_npcs and uid in state.npcs]
    dialogue = DialogueSystem(state, sim.seed)
    facts = build_dialogue_facts(sim, npc)
    vitals = sim.entities.get(sim.player_id, Vitals)
    tree = load_dialogue_tree()
    allowed = dialogue.available_topics(npc, sim.clock.minute, vitals, facts, topics)
    rows.extend(("story:" + key, tree.nodes[key].label) for key in allowed)
    return rows


def follow(sim, npc, choice, label, parent):
    """Retain each utterance. Returning to it cannot spend coins or replay a question."""
    if language.barrier(sim.state, npc):
        return None
    action, _, subject = choice.partition(":")
    if action == "story":
        dialogue = DialogueSystem(sim.state, sim.seed)
        scene = dialogue.scene(npc, sim.clock.minute, sim.entities.get(sim.player_id, Vitals),
                               known=npc.uid in sim.state.discovered_npcs, topic=subject,
                               facts=build_dialogue_facts(sim, npc))
        reply = scene.opening
        tree = load_dialogue_tree()
        rows = [("story:" + option.next_topic, option.label) for option in scene.options
                if option.next_topic in tree.nodes and option.key != "back"]
    else:
        uid = subject if action == "relative" else ""
        if uid:
            subject = "kin_person"
        reply = sim.execute(ConverseCommand(sim.player_id, npc.uid, subject, uid)).chat_reply
        rows = practical_links(sim, npc, subject)
    path = (*parent.payload.get("path", ()), choice)
    # Avoid cycles between linked storylets and bound the conversation stack.
    rows = [(key, line) for key, line in rows if key not in path] if len(path) < 12 else []
    return RouteState("thread", label, payload=dict(question=label, reply=reply, links=rows, path=path))
