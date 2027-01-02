"""Questions disclose only what this speaker can tell the player here."""
from worldseed.entities.components import Inventory, Vitals
from . import assault_response, encounter, personal_trade, place_knowledge as places
from .dialogue import DialogueOption, DialogueSystem
from .npc_knowledge import NPCKnowledgeSystem
from . import skills, social_actions, kin_talk, land_titles, situated_talk

LOCAL = {
    "place": "Where are we?",
    "market": "Where can I trade?",
    "roads": "Where do the roads lead?",
    "conditions": "Is it safe to travel?",
    "animals": "What wildlife should I watch for around here?",
    "plants": "Which crops grow well here?",
}
PERSONAL = {
    "well": "How are you feeling?",
    "work": "How do you earn your living?",
    "family": "Do you have family nearby?",
    "bond": "How do you feel about me?",
    "origin": "Where are you from?",
    "expertise": "What have you learned in your trade?",
    "allegiance": "Who do you answer to?",
    "native_tongue": "Which language do you speak?",
    "bluff": "The council sent me.  ·  Lie",
    "flatter": "Everyone here looks up to you.  ·  Flatter",
}
QUESTIONS = {**LOCAL, **PERSONAL, **kin_talk.QUESTIONS, **situated_talk.QUESTIONS,
             "kin_person": "Tell me more about your relative.", "market_news": "How are food prices?"}


def speaker(sim, uid):
    person = sim._conversation_target(uid, notify=False)
    if not person or person.hp <= 0 or uid in assault_response.opponents(sim.state):
        return None
    inside = sim.interiors.player_presence()
    if inside:
        from .interiors import segment_clear
        plan = sim.interiors.current_plan()
        other = sim.state.interior_actors[uid]
        from .market_counter import across_desk
        if not plan or not (segment_clear(plan, (inside.x, inside.y), (other.x, other.y), radius=1)
                            or across_desk(sim,person,inside,other)):
            return None
    return person


def attitude(npc):
    rel = npc.relationships.get("player", {})
    if rel.get("fear", 0) >= 35:
        return "Frightened"
    if rel.get("trust", 0) < 0:
        return "Wary"
    if rel.get("trust", 0) >= 25 or rel.get("affection", 0) >= 25:
        return "Friend"
    if rel.get("familiarity", 0) >= 12 or rel.get("trust", 0) >= 8:
        return "Friendly"
    return "Acquaintance"


def greeting(sim, npc):
    from .language import spoken, translate
    return translate(sim.state, spoken(sim.state, npc), _greeting(sim,npc))


def _greeting(sim, npc):
    from .road_talk import greeting as company_greeting
    line = company_greeting(sim.state, npc)
    if line:
        return line
    if npc.uid not in sim.state.introduced_npcs:
        return "I don’t think we’ve met. What’s your name?"
    from .stealth_response import recently_spotted
    if recently_spotted(npc,sim.clock.minute):
        return "I saw you creeping around. Is there something you need?"
    if npc.tasks and npc.tasks[0].get("action") == "tavern" and npc.uid in sim.state.interior_actors:
        from .tavern_rounds import intoxication
        if intoxication(npc, sim.clock.minute) >= 105:
            return "I think that's enough ale. Is that one door or two?"
        if sim.state.interior_actors[npc.uid].action.startswith("playing dice"):
            return "Hold on a moment. I've got copper on this roll."
        if npc.uid in sim.state.tavern_guests:
            return "I've got a bed upstairs tonight. A good thing, too."
        return "Pull up a chair. How's your day been?"
    relationship = attitude(npc)
    if relationship in ("Friendly", "Acquaintance"):
        if npc.hp < 60:
            return "I could use a healer. Can you make this quick?"
        if npc.thirst >= 65:
            return "You haven’t got a drink to spare, have you?"
        if npc.hunger >= 65:
            return "I was hoping to find something to eat. Do you have a moment?"
        hour = sim.clock.minute // 60 % 24
        if hour < 5 or hour >= 22:
            return "Still up at this hour? What’s on your mind?"
        if npc.occupation == "merchant":
            return "Looking for something, or have you brought me goods?"
        if npc.occupation == "guard":
            return "Everything all right? I’m listening."
    return {
        "Frightened": "Keep your distance. What do you want?",
        "Wary": "I remember you. Make it quick.",
        "Friend": f"Good to see you, {sim.state.player_name or 'friend'}. How have you been?",
        "Friendly": "It’s good to see you again. What’s on your mind?",
        "Acquaintance": "Hello again. What can I do for you?",
    }[relationship]


def _direction(point, dest):
    dx, dy = dest.x-point.x, dest.y-point.y
    if abs(dx)+abs(dy) < 3:
        return "right here"
    vertical = ("north" if dy < 0 else "south") if abs(dy)*2 >= abs(dx) else ""
    horizontal = ("west" if dx < 0 else "east") if abs(dx)*2 >= abs(dy) else ""
    return f"{vertical}{horizontal} of here"


def _public(sim, npc, topic):
    """Public landmarks can be pointed out on site. Distant claims still need trust."""
    if topic == "conditions":
        return True
    town = sim.state.settlements.get(npc.settlement_id)
    point = sim.player_pos
    if not town or point.z != 0 or abs(point.x-town.x)+abs(point.y-town.y) > 100:
        return False
    return topic in ("place", "market") and places.public_information(sim.state, npc)


def _local(sim, npc, topic, town):
    state, point, now = sim.state, sim.player_pos, sim.clock.minute
    if topic == "conditions":
        weather = sim.environment.weather.at(now, point.x, point.y)
        caution = []
        if weather.get("storm_intensity", 0) >= 25:
            caution.append("a storm is passing over us")
        elif weather.get("rain", 0):
            caution.append("the ground may be slippery")
        if weather.get("fog", 0) >= 20:
            caution.append("fog makes it hard to see")
        if not 6 <= now // 60 % 24 < 19:
            caution.append("it’s dark out")
        if caution:
            return "I’d wait. " + (", and ".join(caution)).capitalize() + "."
        return "You’ve got daylight and the weather looks fair. I can’t vouch for what’s around the next bend."
    if topic == "roads":
        reports = places.testimony(state, npc, now)
        other = [(uid, row) for uid, row in reports.items() if uid != npc.settlement_id]
        if not other:
            return "I don’t know the other towns well enough to give directions."
        uid, row = next(((u, r) for u, r in other if u not in state.discovered_settlements), other[0])
        places.record_reports(state, {uid:row})
        town = state.settlements[uid]
        lead = "I’ve heard " if row["kind"] == "rumor" else ""
        line = lead + f"{town.name} is {_direction(point, town)}."
        if row["note"]:
            road, *details = row["note"].removeprefix("Trade road ").split(" · ")
            line += " The trade road is " + road + "."
            for detail in details:
                line += " " + detail.capitalize() + "."
        return line
    building = sim.interiors.current_plan() if sim.interiors.player_presence() else None
    if topic == "place":
        prefix = ""
        if building:
            p = sim.interiors.player_presence()
            room = sim.interiors.room_at(p.x, p.y)
            prefix = f"We’re in {building.name}" + (f", in the {room.name.lower()}" if room else "") + ". "
        if not town:
            return prefix + "I’m a stranger to these parts myself."
        places.record_reports(state, {town.uid:places.report(npc, town, now, "directions")})
        if point.z != 0 or abs(point.x-town.x)+abs(point.y-town.y) > 100:
            return prefix + f"I’m from {town.name}. It’s {_direction(point, town)}."
        trades = [r.replace("_", " ") for r in town.resource_specializations[:2]]
        return prefix + f"This is {town.name}." + (" We make our living from " + " and ".join(trades) + "." if trades else "")
    if building and building.function == "market":
        return "You’re already in the market."
    market = town and sim.settlement_physicalization.destination_for_function(town.uid, ("market",))
    if not market:
        if npc.occupation == "merchant":
            return "You can trade with me. I can’t point you to a nearby market stall."
        return "I can’t point you to a market. Try asking a passing merchant."
    places.record_reports(state, {town.uid:places.report(npc, town, now, "directions")})
    prefix = "Head outside first. " if building else ""
    return prefix + f"The market at {town.name} is {_direction(point, market)}."


def _personal(sim, npc, topic):
    if topic == "origin":
        town=sim.state.settlements.get(npc.settlement_id)
        return f"I come from {town.name}." if town else "I have no settled home."
    if topic == "allegiance":
        faction=sim.state.factions.get(npc.faction_id)
        return f"I belong to {faction.name}." if faction else "I serve no banner."
    if topic == "native_tongue":
        from . import language
        return "I speak "+language.name(sim.state,language.spoken(sim.state,npc))+"."
    if topic == "expertise":
        from . import npc_progression, talents
        from .skill_catalog import SKILLS
        field=SKILLS[npc_progression.discipline(npc)].title
        learned=", ".join(talents.lookup(k).title for k in npc_progression.talents(npc))
        return f"{field} · Level {npc_progression.level(npc)}"+(" · "+learned if learned else "")
    if topic in ("bluff", "flatter"):
        if npc.age < 18:
            return "You should talk to one of the adults."
        rel = npc.relationships.setdefault("player", {})
        skill = "lying" if topic=="bluff" else "manipulation"
        dc = 12 + 3*(npc.occupation in ("guard","merchant")) + max(0,-rel.get("trust",0))//10
        attempt = social_actions.story_check(sim,npc,skill,dc)
        if attempt is None:
            return "You’ve already tried that on me today."
        die, mod, passed, delta = attempt
        skills.practice(sim,skill,4)
        if passed:
            reply = "The council? I’ll take your word for it." if topic=="bluff" else "Really? I’m glad you noticed."
        else:
            reply = "That story doesn’t add up." if topic=="bluff" else "Save the flattery. I know what you’re doing."
        return f"{reply}  ·  {die} {mod:+d} vs {dc}  ·  Trust {delta:+d}"
    if topic == "well":
        if npc.hp < 80 or npc.pain >= 20:
            return "I’m hurting. I could do with some rest and a healer."
        if npc.thirst >= 45:
            return "Parched. I’d be grateful for a drink of clean water."
        if npc.hunger >= 45:
            return "Hungry, to be honest. Do you have any food to spare?"
        if npc.rest >= 55:
            return "I’m worn out. I’m looking forward to a good night’s sleep."
        return "I’m well, thanks for asking. It’s good to stop for a moment."
    if topic == "bond":
        return {
            "Frightened":"I don’t feel safe around you. Please leave me be.",
            "Wary":"I’m still wary of you. Give me time.",
            "Friend":"I consider you a friend. I’d trust you with my troubles.",
            "Friendly":"I like your company. We should talk more often.",
            "Acquaintance":"We’ve only just met. I’d like to know you better.",
        }[attitude(npc)]
    role = npc.occupation.replace("_", " ")
    title = ("an " if role[:1].lower() in "aeiou" else "a ") + role
    job = sim.registry.settlement_processes.get(npc.assigned_process_id)
    goods = [sim.registry.items[i].name.lower() for i in sorted(job.outputs) if i in sim.registry.items] if job else []
    if npc.age < 18:
        return "I’m still learning what I’d like to do."
    if npc.employment:
        from .careers import work_title
        return f"I work as a {work_title(npc)}. I earn {npc.employment['rate']} copper an hour."
    if role == "unemployed":
        return "I’m looking for work. I check the job boards and ask foremen about openings."
    if npc.workplace_id:
        from .workplace_hiring import supervisor
        if board := supervisor(sim, npc):
            return (f"I’m {title} and I lead the {board.title.lower()} crew. "
                    "Ask me about work, or check the job board at our entrance.")
    if role == "guard":
        return "I keep watch for trouble. If you see someone under attack, call for a guard."
    if role == "merchant":
        return "I’m a merchant. Ask me what I’m carrying if you’d like to trade."
    return f"I’m {title}." + (f" Lately I’ve been working on {goods[0]}." if goods else "")


def _threat(sim, npc):
    state = sim.state
    rel = npc.relationships.setdefault("player", {})
    if rel.get("fear", 0) >= 35 or rel.get("last_threat_day", -1) == sim.clock.minute // 1440:
        return "I’ve had enough. Leave me alone."
    rel["last_threat_day"] = sim.clock.minute // 1440
    force = sim.player_attribute("strength") + sim.player_skill("melee") + 3*bool(state.player_readied_weapon)
    resolve = 6 + npc.skills.get("melee", 0) + 5*(npc.occupation == "guard") - npc.pain//15
    force += skills.bonus(sim,"intimidation")//2
    extra,demand,fear = social_actions.pressure(sim,npc,rel)
    force += extra
    skills.practice(sim,"intimidation",4)
    yields = force > resolve
    escape = social_actions.power(state,"intimidation","escape")
    if not yields and resolve-force>=escape and not sim.interiors.player_presence() and not state.tactical_foe:
        state.tactical_foe = npc.uid
    assault_response.report(sim, npc, "coercion")
    if not yields:
        return "You’ll get nothing from me. Help! I’m being robbed!"
    rel["fear"] = max(fear, rel.get("fear", 0))
    if rush := social_actions.power(state,"intimidation","adrenaline"):
        vitals = sim.entities.get(sim.player_id,Vitals)
        vitals.stamina = min(100,vitals.stamina+rush)
    amount = min(demand, npc.wealth)
    if amount < 1:
        return "Please, I haven’t got a single coin."
    npc.wealth -= amount
    sim.entities.get(sim.player_id, Inventory).add(personal_trade.COIN, amount)
    return f"Take the {amount} copper. Just leave me alone."


def converse(sim, cmd):
    npc = speaker(sim, cmd.npc_uid)
    state, subject = sim.state, cmd.subject
    if not npc:
        return "You can no longer speak with them."
    from . import language, language_talk
    code = language.spoken(state,npc)
    if subject in ("threat", "punch"):
        if npc.age < 18 or npc.uid in state.player_party:
            return "You can’t threaten a child or companion."
        if subject=="threat":
            purse = npc.wealth
            reply = _threat(sim,npc)
            if language.level(state,code) >= language.FLUENT:
                return reply
            paid = purse - npc.wealth
            outcome = (f"They hand over {paid} copper." if paid else "They hand over no coin.")
            return f"You don’t understand their words, but they understand your threat. {outcome}"
        return encounter.indoor_strike(sim,npc)
    if subject.startswith(("language:","study:")):
        return language_talk.attempt(sim, npc, subject)
    if reason := language.barrier(state,npc,subject):
        return reason
    if npc.uid not in state.introduced_npcs or npc.uid not in state.discovered_npcs:
        return "Tell me your name first."
    if subject.startswith("locate:"):
        from .town_directions import ask
        return ask(sim, npc, subject)
    if subject.startswith("rapport:"):
        from . import rapport
        key = subject.partition(":")[2]
        if key not in rapport.LINES:
            return "I don’t understand."
        reply = rapport.exchange(sim, npc, key)
        places.remember(state, npc, subject, rapport.LINES[key], reply, sim.clock.minute)
        return reply
    if subject == "harvest_job" and npc.occupation == "farmer":
        from .harvest_rights import accept
        return accept(sim, npc)
    if subject in ("inn_food", "inn_room"):
        from .taverns import exchange
        return exchange(sim, npc, cmd)
    if subject in ("buy", "sell", "gift"):
        return personal_trade.exchange(sim, npc, cmd)
    if subject in ("buy_field", "sell_field") or subject in land_titles.real_estate.ACTIONS:
        return land_titles.exchange(sim, npc, cmd)
    if subject == "chart":
        return places.buy_chart(sim, npc.uid, sim.entities.get(sim.player_id, Inventory))
    if subject not in QUESTIONS:
        return "I don’t understand."
    from .outlaws import company
    district=company(state,npc)
    if (subject in ("place","market","roads","conditions") and district and district["camp"]
            and npc.uid in district["roster"] and (npc.uid.startswith("bandit:")
            or district["captives"].get(npc.uid,{}).get("site")=="stockade")):
        from .road_talk import directions
        reply=directions(sim,npc,district,subject)
    elif subject == "family" or subject.startswith("kin_"):
        reply = kin_talk.answer(state, npc, subject, cmd.item_id)
    elif subject in situated_talk.QUESTIONS:
        reply = situated_talk.answer(sim, npc, subject)
    elif subject in PERSONAL:
        reply = _personal(sim, npc, subject)
        if subject in ("work","origin","expertise","native_tongue","allegiance"):
            # Preserve what was said even after the 48 most recent exchanges roll off.
            npc.backstory["answer_"+subject] = (npc.occupation.replace("_"," ").title()
                    if subject=="work" and npc.age>=18 else reply[:512])
        if subject == "work" and npc.age >= 18 and not language.barrier(state,npc):
            knowledge = NPCKnowledgeSystem(state, sim.registry, sim.economy)
            _, facts = knowledge.answer(npc, "skills")
            if "hint" in facts:
                hint = facts["hint"]
                material = sim.registry.items[hint["item_id"]].name.lower()
                station = sim.registry.structures[hint["station_id"]].name.lower()
                reply += f" If you’d like to try it, bring {material} to the {station}."
                knowledge.disclose(facts)
        if subject in ("well", "work"):
            from .rapport import scores, changes, next_turn
            before = scores(npc)
            option = DialogueOption(subject, QUESTIONS[subject], reply, trust_delta=2+skills.bonus(sim,"conversation")//4,
                                    affection_delta=2 if subject=="well" else 1, familiarity_delta=4)
            if DialogueSystem(state, sim.seed).apply_option(npc, option, sim.clock.minute):
                social_actions.small_talk(sim,npc,subject)
                skills.practice(sim,"conversation",3)
                reply += changes(npc,before)
            else:
                reply += "  ·  " + next_turn(sim.clock.minute)
        elif subject == "bond":
            from .rapport import standing
            reply += "\n" + standing(sim,npc)
    elif subject in ("animals", "plants", "market_news"):
        knowledge = NPCKnowledgeSystem(state, sim.registry, sim.economy)
        reply, facts = knowledge.answer(npc, subject)
        if facts:
            knowledge.disclose(facts)
    elif not places.willing_to_guide(state, npc) and not _public(sim, npc, subject):
        reply = "I don’t know you well enough to give directions."
    else:
        reply = _local(sim, npc, subject, state.settlements.get(npc.settlement_id))
    places.remember(state, npc, subject, QUESTIONS[subject], reply, sim.clock.minute)
    return reply
