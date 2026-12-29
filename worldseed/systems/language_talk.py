"""A short exchange can teach a word before names and directions are understood."""
from . import language as lang

# A visible action, a short utterance containing its object and its exact sense.
ACTIONS = {
    "cup": ("Mime taking a drink", (
        ("water", "Here is some water."), ("drink", "Do you need a drink?"),
        ("cup", "Give back the cup."), ("river", "Follow the river."),
        ("rain", "Wait for rain."), ("well", "Draw it from the well."))),
    "road": ("Trace a road in the air", (
        ("road", "You need the north road."), ("market", "The road leads to the market."),
        ("home", "Are you far from home?"), ("bridge", "Look for the bridge."),
        ("north", "Go north."), ("gate", "Start at the gate."))),
    "hands": ("Offer an open palm", (
        ("give", "What will you give me?"), ("bread", "Would you like bread?"),
        ("buy", "Do you want to buy it?"), ("coin", "Have you a coin?"),
        ("work", "I have work to do."), ("help", "Thank you for your help."))),
    "teach": ("Ask for a language lesson", (
        ("name", "My name comes first."), ("friend", "I call you friend."),
        ("hello", "Hello again!"), ("good", "Good to see you."),
        ("trade", "We can trade."), ("town", "We live in this town."),
        ("food", "There is food."), ("night", "Stay for the night."),
        ("sun", "Look at the sun."), ("fire", "Warm yourself by the fire."),
        ("book", "Can you read this book?"), ("story", "Tell me a story."),
        ("day", "Have a good day."), ("learn", "We learn together."))),
}


def patience(npc):
    r = npc.relationships.get("player", {})
    if r.get("fear",0) >= 35 or r.get("trust",0)<-6:
        return 0
    if ({"kind","patient"} & set(npc.traits) or npc.occupation in ("scholar","priest")
            or r.get("trust",0)>=20):
        return 3
    if {"suspicious","greedy"} & set(npc.traits) or npc.hunger>=70 or npc.pain>30:
        return 1
    return 2


def _listen(sim, npc, code):
    """Use the actual introduction, hunger or greeting line, excluding personal names."""
    from .conversation import _greeting
    line = _greeting(sim,npc)
    known = sim.state.player_vocabulary.get(code, ())
    ignored = set((sim.state.player_name or "").lower().split())
    for token in lang.TOKEN.findall(line):
        meaning = token.lower()
        if (len(meaning)>3 and meaning.isalpha() and meaning not in known and meaning not in ignored
                and lang.translate(sim.state,code,token)!=token):
            return meaning,line


def choices(sim, npc):
    state = sim.state
    code = lang.spoken(state, npc)
    unknown = lang.level(state,code)<lang.FLUENT
    if not unknown:
        code = lang.native(state,npc)
    if lang.level(state,code)>=100:
        return []
    known = state.player_vocabulary.get(code, ())
    result = []
    if unknown and _listen(sim,npc,code):
        result.append(("language:listen","Echo their greeting"))
    for action,(title,lessons) in ACTIONS.items():
        if action!="teach" and not unknown:
            continue
        if any(key not in known for key,_ in lessons):
            if action=="teach" and not unknown:
                title = "Study " + lang.name(state,code)
            result.append(("language:"+action,title))
    return result


def study_codes(state,npc):
    def available(code):
        words = state.player_vocabulary.get(code,())
        return len(words)<len(lang.meanings()) or bool(topics(state,code))
    return tuple(code for code in lang.teaching_codes(state,npc) if available(code))


def topics(state,code):
    known = set(state.player_vocabulary.get(code,()))
    result = []
    digits = sum(key in known for key in lang.DIGITS)
    if digits < 10 and lang.level(state,code) < 100:
        result.append((f"study:Numerals:{code}",f"Numerals · {digits}/10"))
    for title,meanings in lang.categories().items():
        count = sum(key in known for key in meanings)
        if count<len(meanings):
            result.append((f"study:{title}:{code}",f"{title} · {count}/{len(meanings)}"))
    return result


def attempt(sim, npc, subject):
    state = sim.state
    study = subject.startswith("study:")
    if study:
        theme,_,code = subject[6:].partition(":")
        if code not in study_codes(state,npc) or subject not in dict(topics(state,code)):
            return "They have no such lesson."
        action = "teach"
    else:
        if subject not in dict(choices(sim,npc)):
            return "There is no new lesson here."
        code = lang.spoken(state,npc)
        if lang.level(state,code)>=lang.FLUENT:
            code = lang.native(state,npc)
        action = subject.partition(":")[2]
    teach = action=="teach"
    disposition = patience(npc)
    rel = npc.relationships.setdefault("player",{})
    period = sim.clock.minute//180
    if disposition==0:
        return "They back away and refuse to help."
    if rel.get("lesson_period") != period:
        rel.update(lesson_period=period, lesson_turns=0, lesson_misses=0)
    from .talents import power
    extra = power(state,"conversation","patient") if disposition==3 else 0
    if disposition<3:
        extra += power(state,"linguistics","impatient" if disposition==1 else "regular")
    if rel["lesson_turns"] >= (0,3,6,10)[disposition] + extra:
        return "They need a break. Try someone else or come back later."
    rel["lesson_turns"] += 1
    willing = (disposition==3 or npc.occupation=="merchant" or rel.get("trust",0)>=4-power(state,"linguistics","teacher")
               or (study and disposition>=2)
               or lang.spoken(state,npc)==lang.TRADE)
    if teach and not willing:
        return "They shake their head. Try a gesture or a more patient teacher."
    known = state.player_vocabulary.get(code, ())
    if study:
        lesson = lang.DIGITS if theme=="Numerals" else lang.categories()[theme]
        meaning = next(w for w in lesson if w not in known)
        line = lang.recite(state,code,meaning)
    elif action=="listen":
        meaning,line = _listen(sim,npc,code)
    else:
        meaning,line = next(pair for pair in ACTIONS[action][1] if pair[0] not in known)
    difficulty = (10 if teach else 36) - 7*(disposition-1) - min(10,rel.get("trust",0)//3)
    success, result = lang.check(sim,code,meaning,difficulty,"lesson" if teach else "gesture")
    if success:
        tag = "theme" if study else "road_sign" if action=="road" else action
        if action!="listen" and (count:=power(state,"linguistics",tag)):
            pool = lesson if study else [word for word,_ in ACTIONS[action][1]]
            words = state.player_vocabulary[code]
            extra = [w for w in pool if w not in words][:min(count,max(0,lang.MAX_WORDS-len(words)))]
            words.extend(extra)
            if extra:
                result += f" · {len(extra)} extra words"
        if rel["lesson_turns"]==1 and disposition>=2 and lang.level(state,code)<100:
            rel["trust"] = min(100,rel.get("trust",0)+1+power(state,"linguistics","opening"))
    else:
        rel["lesson_misses"] += 1
        if disposition==3:
            result += ". They repeat it slowly."
        elif rel["lesson_misses"] >= disposition+power(state,"linguistics","miss"):
            rel["trust"] = max(-100,rel.get("trust",0)-2)
            result += ". They frown. Trust −2."
        else:
            result += ". They look puzzled."
    spoken = line if study else lang.translate(state,code,line)
    return "“" + spoken + "”\n" + result
