"""Short, retained conversations with a single person at speaking distance."""
from worldseed.entities.components import Inventory
from worldseed.systems.careers import work_title
from worldseed.sim.commands import AskHomeCommand, ConverseCommand, IntroduceNPCCommand, LessonCommand
from worldseed.systems import conversation, land_titles, language, language_talk, mentoring, personal_trade, rapport, town_directions
from . import chat_threads
from .session import NavigationStack, RouteState

PURPOSES = {"local":"The local area", "trade":"Trade", "personal":"Get to know each other", "confront":"Confront"}
WARNINGS = {
    "threat":"Demand their purse. They can report you, call for help or fight back.",
    "punch":"Throw a jab. They may strike back. Witnesses can report the assault.",
}


def choices(sim, target, route):
    key = route.route_id
    if key == "thread":
        return [*route.payload["links"], ("back", "Back")]
    if key == "deeds":
        return [(f"deed:{i}", deed.label) for i, deed in enumerate(route.payload["deeds"])] + [("back", "Back")]
    if key == "frontier":
        from worldseed.systems.frontier_actions import choices as terms
        return [("terms:"+action,line) for action,line in terms(sim,target)]+[("back","Back")]
    if key == "tavern":
        room = route.payload.get("room")
        return [(f"tavern:{i}", line) for i, (line, cmd) in enumerate(route.payload["terms"])
                if not room or cmd.item_id == room] + [("back", "Back")]
    if key == "chat":
        lessons = language_talk.choices(sim, target)
        if any(language.level(sim.state,code)<100 for code in language_talk.study_codes(sim.state,target)):
            lessons.append(("languages","Practise vocabulary"))
        if language.level(sim.state, language.spoken(sim.state, target)) < language.FLUENT:
            rows = [] if target.uid in sim.state.introduced_npcs else [("introduce","Exchange names")]
            if target.uid in sim.state.introduced_npcs:
                if not language.barrier(sim.state,target,"conversation"):
                    rows.append(("personal",PURPOSES["personal"]))
                if not language.barrier(sim.state,target,"trade"):
                    rows.append(("trade",PURPOSES["trade"]))
                    rows.append(("local",PURPOSES["local"]))
            return rows + lessons + [("confront","Confront")]
        if target.uid not in sim.state.introduced_npcs:
            return [("introduce","Introduce yourself"), ("confront","Confront")]
        rows = list(PURPOSES.items()) + lessons
        if target.occupation == "potter":
            level = target.skills.get("pottery",1)
            rows.insert(0, ("wheel_advice",f"Can you teach me to throw clay? · Potter {level}"))
        if target.occupation == "innkeeper":
            rows[0:0] = [("tavern", "Do you have a room for the night?"), ("inn_food", "What’s on the menu?")]
        if target.workplace_id:
            from worldseed.systems.workplace_hiring import supervisor
            if board := supervisor(sim, target):
                rows.append(("foreman", f"Foreman · Any work at the {board.title.lower()}?"))
        return rows
    if key=="wheel_advice":
        from worldseed.systems.potters import TIPS
        return [(f"wheel_tip:{i}",question) for i,(question,_) in enumerate(TIPS)]
    if key=="languages":
        return [("tongue:"+code,f"{language.name(sim.state,code)} · {language.level(sim.state,code)}%")
                for code in language_talk.study_codes(sim.state,target)
                if language.level(sim.state,code)<100] or [("back","All languages mastered")]
    if key=="vocabulary":
        code = route.payload["code"]
        if language.level(sim.state,code)>=100 or code not in language_talk.study_codes(sim.state,target):
            return [("back","Finish the lesson")]
        return language_talk.topics(sim.state,code) or [("back","Finish the lesson")]
    if key == "places":
        return [("locate:"+tag, row["label"]) for tag,row in town_directions.script()["places"]["choices"].items()]
    if key == "local":
        rows = [*conversation.LOCAL.items(), ("resources","What goods come from your town?"),
                ("surroundings",conversation.QUESTIONS["surroundings"])]
        if not language.barrier(sim.state,target,"place"):
            rows.insert(1, ("places", "Could you point me to a shop, farm or noticeboard?"))
        return [(k, line) for k, line in rows if k=="places" or not language.barrier(sim.state, target, k)]
    if key == "rapport":
        rows = [("rapport:"+k, line) for k,line in rapport.choices(target, sim.clock.minute)]
        if target.hunger >= 45 or target.thirst >= 45:
            rows.insert(0, ("gift", "Offer food or water"))
        if target.age >= 18:
            rows += [(k, conversation.PERSONAL[k]) for k in ("flatter", "bluff")]
        return [(k, line) for k, line in rows if not language.barrier(sim.state, target, k)]
    if key == "personal":
        rows = [(k, line) for k,line in conversation.PERSONAL.items()
                if k not in ("bluff","flatter") and not language.barrier(sim.state,target,k)]
        rows.extend([("rapport","Can we talk for a moment?"), ("gift","Offer a gift")])
        if language.barrier(sim.state,target):
            return rows
        if any(language.level(sim.state,code)<100 for code in language_talk.study_codes(sim.state,target)):
            rows.append(("languages","Compare word lists"))
        if target.home_id:
            rows.append(("home","Where do you live?"))
        if target.age >= 18:
            rows.append(("lesson","Can you teach me?"))
            if not sim.interiors.player_presence():
                rows.append(("company","Travel or train together"))
        return rows
    if key == "confront":
        rows=[("back","Back down"), ("threat","Demand their money"), ("attack","Prepare to fight")]
        if sim.interiors.player_presence():rows.append(("punch","Throw a punch"))
        return rows
    if key == "trade":
        rows = [("buy","Let's Trade!"),
                ("market_news",conversation.QUESTIONS["market_news"]), ("jobs","Do you have work for me?")]
        if target.occupation == "farmer":
            from worldseed.systems.harvest_rights import offer
            if job := offer(sim, target):
                rows.append(("harvest_job", job))
        if target.occupation == "innkeeper":
            rows.extend([("tavern", "May I see the rooms?"), ("inn_food", "What’s on the menu?")])
        if language.barrier(sim.state,target):
            return [row for row in rows if not language.barrier(sim.state,target,row[0])]
        if target.occupation == "merchant":
            rows.append(("chart","Buy a route map · 5 copper"))
            if not sim.interiors.player_presence():
                from worldseed.app import _near_market
                town = sim.state.settlements.get(target.settlement_id)
                if town and _near_market(sim,town.uid) is town:
                    rows.append(("market_stall","Browse the public market"))
        rows.append(("guild", conversation.QUESTIONS["guild"]))
        town = sim.state.settlements.get(target.settlement_id)
        if town and (target.occupation in ("merchant", "farmer", "steward") or target.uid in town.property_owners.values()):
            rows.append(("deeds", "Which homes and properties are available?"))
        return rows
    if key == "gift":
        rows = []
        for i, lot in enumerate(route.payload["offers"]):
            name = sim.registry.items[lot.item].name
            from worldseed.systems.meal_quality import suffix
            name += suffix(sim.state, "player", lot.item)
            useful = personal_trade.needed_gift(target, sim.registry.items[lot.item])
            rows.append((f"item:{i}", f"Give {name}" + (" · Needed now" if useful else "")))
        return rows
    if key == "lesson":
        return [("learn:"+p.key, f"{p.title} · {p.minutes} min") for p in route.payload["plans"]]
    return [("back","Never mind"), ("confirm", route.payload["confirm"])]


def _inspect(ctx, term, target):
    from worldseed.app import _npc_profile_menu
    push, pop = getattr(term,"push_floating_panel",None), getattr(term,"pop_floating_panel",None)
    if push:
        push()
    try:
        _npc_profile_menu(ctx, term, target.uid)
    finally:
        if pop:
            pop()


def _request(ctx, term, target, nav, choice):
    from worldseed import app
    sim = ctx.sim
    if choice == "foreman":
        from .workplace_board import browse
        return browse(ctx, term, nav, target.workplace_id, target)
    if choice == "resources":
        return app._learn_area_from_npc(ctx, target)
    if choice == "home":
        sim.execute(AskHomeCommand(ctx.player_id, target.uid))
    elif choice == "company":
        return app._company_menu(ctx, term, nav, target)
    elif choice == "jobs":
        from .quest_board import choose_quest, submit
        command = choose_quest(ctx, term, nav, target.uid)
        if not command:
            return
        submit(ctx, term, command)
    elif choice == "market_stall":
        result = app._handle_menu(ctx, term, "o", market_uid=target.settlement_id)
        return result if result != app.UI_BACK else None
    elif choice.startswith("learn:"):
        previous = sim.state.conversation_notes[-1:]
        sim.execute(LessonCommand(ctx.player_id, target.uid, choice[6:]))
        notes = sim.state.conversation_notes[-1:]
        if notes and previous != notes and notes[0]["topic"] == "lesson":
            return notes[0]["reply"]
    else:
        reply = sim.execute(ConverseCommand(ctx.player_id, target.uid, choice)).chat_reply
        if choice.startswith("locate:"):
            from .atlas_map import track_report
            track_report(term,sim,target.uid,choice,reply)
        return reply
    return sim.log[-1].message if sim.log else ""


def speak(ctx, term, target):
    from worldseed import app
    sim = ctx.sim
    uid = target.uid
    nav = NavigationStack(RouteState("chat", "Conversation", payload={"reply":conversation.greeting(sim, target)}))
    native = hasattr(term, "_floating_feature_shell")
    portrait = app._npc_portrait(sim, target)
    if getattr(term, '_local_sound', None):
        from worldseed.presentation.score import voice
        term._local_sound.play(voice(target,'hail'),.62,interval=5.)
    last = app.UI_BACK
    topics = set()
    while conversation.speaker(sim, uid) is target:
        route = nav.current
        payload = route.payload
        rows = choices(sim, target, route)
        if route.route_id in ("personal", "local", "trade") and payload.get("links"):
            for i, (key, _) in enumerate(rows):
                if key == payload.get("answered"):
                    links = payload["links"]
                    if len(links)==1:
                        rows[i+1:i+1] = links
                    else:
                        rows[i+1:i+1] = [("follow", chat_threads.topic_title(key,links))]
                    break
        if route.route_id == "chat":
            from worldseed.systems.frontier_actions import choices as terms
            available = dict(terms(sim, target))
            if available:
                if "unlock" in available:
                    label = "Discuss escape or ransom"
                    rows = [row for row in rows if row[0] != "trade"]
                elif target.occupation == "fence":
                    label = "Fence goods and ask for work"
                    rows = [row for row in rows if row[0] != "trade"]
                else:
                    label = "Talk about the company" if uid.startswith("bandit:") else "Ask about local affairs"
                rows.insert(0, ("frontier", label))
            if "pay" in available:
                rows.insert(0, ("terms:pay", available["pay"]))
        known = uid in sim.state.introduced_npcs
        code = language.spoken(sim.state, target)
        foreign = language.level(sim.state,code)<language.FLUENT
        data = dict(speaker=target.name if known else "Stranger", portrait=portrait,
                    role=work_title(target).title() if known else "Unfamiliar face",
                    bond=conversation.attitude(target) if known else "", topic=route.route_id,
                    opening=payload["reply"], question=payload.get("question",""),
                    copper=sim.entities.get(ctx.player_id,Inventory).count(personal_trade.COIN),
                    danger=getattr(payload.get("command"), "subject", "") in WARNINGS,
                    transcript_page=route.scroll, root=nav.depth==1)
        if foreign:
            pct = language.level(sim.state,code)
            patience = ("Withdrawn","Impatient","Unsure","Patient")[language_talk.patience(target)]
            data.update(role=f"{language.name(sim.state,code)} · {pct}%", bond=patience,
                        foreign=True)
            if route.route_id == "chat":
                data["opening"] += "\nSmall talk 25% · Trade and local basics 40% · Details 75%"
        if route.route_id == "gift":
            data["items"] = {f"item:{i}":lot.item for i,lot in enumerate(payload["offers"])}
        if native:
            if route.route_id in ("chat", *PURPOSES) and known and not foreign:
                if route.route_id == "chat":
                    topics = set(dict(rows))
                data["tabs"] = [(k,v) for k,v in (("local","Town"), ("trade","Trade"),
                    ("personal","Personal"), ("confront","Conflict")) if k in topics]
            if route.route_id == "deeds" or route.route_id == "tavern" and payload.get("rooms"):
                from . import property_maps
                reader = property_maps.land if route.route_id == "deeds" else property_maps.lodging
                data.update(plan_map=reader(sim,target,route),offers=[v for k,v in rows if k != "back"],
                            plot_indexes=[int(k.split(":")[1]) for k,_ in rows if k != "back"])
            if len(rows)>1:
                rows = [(k,v) for k,v in rows if (k,v) != ("back","Back")]
            elif rows == [("back","Back")]:
                rows = [("back","Nothing available today")]
            data["start_button"] = nav.depth > 1
        choice = app._stack_menu(term, nav, rows,
                                 presentation="conversation" if native else "npc_dialogue",
                                 presentation_data=data)
        if choice is None:
            if getattr(term, '_local_sound', None):
                term._local_sound.play(voice(target,'bye'),.50,interval=6.)
            return last
        if native and choice.startswith("UI_ACTION:plot:") and data.get("plan_map"):
            index = choice.split(":")[-1]
            if index.isdigit():
                if payload.get("rooms") and int(index) < len(payload["terms"]):
                    payload["room"] = payload["terms"][int(index)][1].item_id
                    route.selected = route.scroll = 0
                elif int(index) < len(rows):
                    route.selected = int(index)
            continue
        if native and choice.startswith("UI_ACTION:chat:"):
            topic = choice.split(":")[-1]
            if topic == "root":
                nav.reset_to_root()
                continue
            if topic not in dict(data.get("tabs",())):
                continue
            nav.reset_to_root()
            route = nav.current
            payload = route.payload
            choice = topic
            rows = choices(sim,target,route)
        if choice == "__BACK__":
            continue
        if choice == "UI_ACTION:portrait_zoom" and native:
            term._show_portrait_popup()
            continue
        if choice in ("UI_ACTION:inspect", "inspect"):
            _inspect(ctx, term, target)
            continue
        if choice in ("UI_ACTION:transcript_next", "UI_ACTION:transcript_previous"):
            route.scroll = max(0, min(data.get("transcript_pages",1)-1,
                                      data.get("transcript_page",0)+(1 if choice.endswith("next") else -1)))
            continue
        if choice not in dict(rows):
            continue
        if conversation.speaker(sim, uid) is not target:
            break
        if choice == "back":
            nav.back()
            continue
        line = dict(rows)[choice]
        if choice=="wheel_advice":
            nav.push(RouteState(choice, line, payload=dict(question=line,
                     reply="Sit beside the wheel and watch my hands. What gives you trouble?")))
            continue
        if choice.startswith("wheel_tip:"):
            from worldseed.systems.potters import TIPS
            payload.update(question=line, reply=TIPS[int(choice.partition(":")[2])][1], links=[])
            route.scroll = 0
            continue
        if choice == "places":
            branch = town_directions.script()["places"]
            nav.push(RouteState("places", line, payload=dict(reply=branch["text"],question=branch["label"])))
            continue
        if choice in ("tavern","inn_food"):
            from .tavern import counter
            offer = counter(sim, target)
            rooms = choice == "tavern"
            offer.payload.update(rooms=rooms, terms=[(v,c) for v,c in offer.payload["terms"]
                                                      if (c.subject == "inn_room") == rooms])
            if rooms and offer.payload["terms"] and native:
                offer.payload["room"] = offer.payload["terms"][0][1].item_id
            offer.title = "Rent a room" if rooms else "Food and drink"
            if not rooms:
                offer.payload["reply"] = "What would you like?" if offer.payload["terms"] else "The kitchen is closed."
            nav.push(offer)
            continue
        if choice.startswith("tavern:"):
            text, cmd = payload["terms"][int(choice.split(":")[1])]
            nav.push(RouteState("confirm", "Confirm", payload=dict(
                command=cmd, confirm=text, question="", reply=text + "?")))
            continue
        if choice == "follow":
            nav.push(RouteState("thread", line, payload=dict(reply=payload["reply"],
                     question=payload["question"], links=payload["links"])))
            continue
        if choice.startswith(("ask:", "story:", "relative:")):
            branch = chat_threads.follow(sim, target, choice, line, route)
            if branch:
                last = nav.push(branch).payload["reply"]
            continue
        if choice == "deeds":
            deeds = land_titles.offers(sim, target)
            if deeds:
                nav.push(RouteState("deeds", line, payload=dict(question=line, deeds=deeds,
                         reply="Each deed covers one address. Residents stay, and their belongings stay theirs. "
                               "Collect rent here. Empty your own storage before selling.")))
            else:
                payload.update(question=line, reply="No property is available here. Ask where we are, "
                               "then try a local farmer or merchant after the harvest.", links=[])
                route.scroll = 0
            continue
        if choice.startswith("deed:"):
            deed = payload["deeds"][int(choice.partition(":")[2])]
            command = ConverseCommand(ctx.player_id, uid, deed.action, deed.token, deed.price)
            nav.push(RouteState("confirm", "Confirm property terms", payload=dict(
                command=command, confirm=line, question="", reply=line + "?")))
            continue
        if choice=="frontier":
            from worldseed.systems.road_talk import greeting
            opening = greeting(sim.state, target) or "What do you propose?"
            nav.push(RouteState("frontier","Terms",payload=dict(
                reply=language.translate(sim.state,code,opening),question=line)))
            continue
        if choice.startswith("terms:"):
            from worldseed.sim.commands import FrontierCommand
            reply=sim.execute(FrontierCommand(ctx.player_id,uid,choice[6:])).chat_reply
            payload.update(reply=reply,question=line)
            route.scroll=0
            last=reply
            continue
        if choice=="languages":
            nav.push(RouteState("languages","Spoken languages",payload=dict(
                reply="Choose a language this person speaks. Repeating an unfamiliar word can take several tries.")))
            continue
        if choice.startswith("tongue:"):
            code = choice.partition(":")[2]
            nav.push(RouteState("vocabulary",language.name(sim.state,code),payload=dict(
                code=code,reply="Choose a subject. Listen to their example and repeat the quoted word.")))
            continue
        if choice == "rapport":
            nav.push(RouteState("rapport", line, payload={
                "reply":rapport.standing(sim, target), "question":line}))
            continue
        if choice in PURPOSES:
            if choice=="confront" and (target.age < 18 or target.uid in sim.state.player_party):
                route.payload.update(reply="You can’t threaten a child or companion.",question="")
                continue
            nav.push(RouteState(choice, line, payload={"reply":payload["reply"], "question":payload.get("question","")}))
            continue
        if choice in ("buy","sell"):
            if getattr(term, "_local_sound", None) and target.sex == "male":
                term._local_sound.play("oath_trade",.48,interval=10.)
            from .counter_trade import trade_with_person
            reply = trade_with_person(ctx,term,nav,target,choice)
        elif choice == "gift":
            offers = personal_trade.offers(sim, target, choice)
            if offers:
                nav.push(RouteState(choice, "Give", payload=dict(reply="Choose one item to offer.", question=line, offers=offers)))
                continue
            reply = "You have no suitable gifts to offer."
        elif choice == "lesson":
            plans, reply = mentoring.lessons(sim, target)
            if plans:
                nav.push(RouteState(choice, "Lessons", payload=dict(reply=reply, question=line, plans=plans)))
                continue
        elif choice in WARNINGS or choice.startswith("item:"):
            if choice in WARNINGS:
                command = ConverseCommand(ctx.player_id,uid,choice)
                note = WARNINGS[choice]
            else:
                lot = payload["offers"][int(choice.split(":",1)[1])]
                command = ConverseCommand(ctx.player_id,uid,route.route_id,lot.item,lot.price)
                name = sim.registry.items[lot.item].name
                note = f"Give one {name.lower()}?"
            nav.push(RouteState("confirm", "Your decision",
                                payload=dict(command=command, confirm=line, question="", reply=note)))
            continue
        elif choice == "confirm":
            command = payload["command"]
            reply = sim.execute(command).chat_reply
            if command.subject in WARNINGS:
                return reply
            line = payload["confirm"]
            nav.back()
            if nav.current.route_id == "deeds" and command.subject == "buy_building" and native:
                fresh = land_titles.offers(sim,target)
                nav.current.payload["deeds"] = fresh
                nav.current.selected = next((i for i,d in enumerate(fresh)
                                             if d.parcel == command.item_id.split("|")[0]),0)
            elif nav.current.route_id in ("deeds", "tavern"):
                nav.back()
            if nav.current.route_id == "gift":
                offers = personal_trade.offers(sim, target, command.subject)
                if offers:
                    nav.current.payload["offers"] = offers
                else:
                    nav.back()
            route = nav.current
        elif choice == "introduce":
            sim.execute(IntroduceNPCCommand(ctx.player_id,uid))
            if uid not in sim.state.introduced_npcs:
                break
            line = f"I’m {sim.state.player_name or 'Wanderer'}. What’s your name?"
            reply = language.translate(sim.state,code,"My name is") + " " + target.name + ". " + language.translate(sim.state,code,"Good to meet you.")
            route.selected = 0
        elif choice == "attack":
            result = app._encounter_action(ctx,term,uid)
            if result == app.UI_BACK:
                nav.back()
                continue
            return result
        else:
            reply = _request(ctx, term, target, nav, choice)
        if reply:
            last = reply
            route.payload.update(reply=reply, question=line, answered=choice,
                                 links=chat_threads.practical_links(sim, target, choice))
            route.scroll = 0
    return "You can no longer speak with them."
