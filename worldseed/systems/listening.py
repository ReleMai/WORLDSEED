"""What the player hears on the local clock. No simulation work in the HUD."""

from dataclasses import dataclass
from functools import partial
from heapq import nsmallest
from itertools import combinations
from math import hypot

from worldseed.core.coords import WorldPos
from worldseed.core.rng import hash_u64
from . import language, skills, town_talk, trauma
from .recovery import STANDING_RECOVERY
from .talents import power

PERIOD = 8
MAX_VOICES = 24
MAX_GAP = 4


@dataclass(frozen=True)
class Voice:
    npc: object
    x: float
    y: float
    distance: float


@dataclass(frozen=True)
class Speech:
    uid: str
    text: str
    space: str
    until: int
    tone: str = "normal"
    emoji: str = ""
    duration: int = 3


def _voices(sim, reach, inside):
    point, state = sim.player_pos, sim.state
    if inside:
        from .surroundings import through_room
        from .interior_state import UNIT
        plan = sim.interiors.current_plan()
        if not plan:
            return
        candidates = ((state.npcs.get(uid), actor.x/UNIT, actor.y/UNIT, actor)
                      for uid, actor in sim.interiors.actors_in_space(inside.space_id))
        x, y = inside.x/UNIT, inside.y/UNIT
    else:
        candidates = ((npc, npc.x+npc.fx, npc.y+npc.fy, None)
                      for npc in sim.npcs.nearby_npcs(point, int(reach)+1)
                      if npc.uid not in state.interior_actors)
        x, y = point.x+state.player_fx, point.y+state.player_fy
    cache = {}
    from .beast_alarm import alert
    for npc, nx, ny, actor in candidates:
        if not inside and alert(npc,sim.clock.minute):
            continue
        if (not sim.stealth._awake(npc, sim.clock.minute, actor)
                or trauma.blackout(npc.wounds, sim.clock.minute)):
            continue
        distance = hypot(x-nx, y-ny)
        if distance > reach:
            continue
        if inside:
            if not through_room(plan, (inside.x, inside.y), (actor.x, actor.y)):
                continue
        elif not sim.stealth.visible_from(point, WorldPos(npc.x, npc.y, npc.z), cache):
            continue
        yield Voice(npc, nx, ny, distance)


def _pair(sim, inside, voices, roll):
    # Vary speakers among the closest few actual pairs. Limit wall queries in
    # crowds, and never pair guards with the raiders they are pursuing.
    choices = []
    for a, b in combinations(voices, 2):
        if hypot(a.x-b.x, a.y-b.y) > MAX_GAP:
            continue
        if a.npc.uid.startswith("bandit:") != b.npc.uid.startswith("bandit:"):
            continue
        choices.append((a,b))
    choices.sort(key=lambda pair: pair[0].distance+pair[1].distance)
    if not choices:
        return
    offset = roll % min(4, len(choices))
    cache = {}
    for a, b in (choices[offset:]+choices[:offset])[:MAX_VOICES]:
        if inside:
            from .surroundings import through_room
            from .interior_state import UNIT
            start, end = ((round(v.x*UNIT),round(v.y*UNIT)) for v in (a,b))
            if not through_room(sim.interiors.current_plan(), start, end):
                continue
        else:
            start, end = (WorldPos(v.npc.x, v.npc.y, v.npc.z) for v in (a,b))
            if not sim.stealth.visible_from(start, end, cache):
                continue
        return (b,a) if roll & 16 else (a,b)


def fragments(text, clarity, roll, rank):
    """Drop whole words. Distance removes a stable subset, never a new roll per frame."""
    if clarity >= 100:
        return text, 100
    words = text.split()
    kept = 0
    result = []
    for i, word in enumerate(words):
        extra = 0
        if word[0].isdigit():
            extra = 5*rank("numbers")
        elif word.strip(".?!,").lower() in town_talk.DIRECTIONS:
            extra = 5*rank("roads")
        if (roll+37*i) % 100 < clarity+extra or i == roll % len(words):
            result.append(word)
            kept += 1
        elif not result or result[-1] != "…":
            result.append("…")
    return " ".join(result), 100*kept//len(words)


def _remember(state, topic, words, percent, rank):
    if topic == "market":
        if not rank("trade") or percent < 100-4*rank("trade"):
            return
    elif topic not in ("jobs","raiders","prison","council") or percent < 85-3*rank("notes"):
        return
    if words not in state.player_rumors:
        state.player_rumors.append(words)
        del state.player_rumors[:-40]


def _study(sim, code, text, rank):
    if rank and code != language.TRADE and language.level(sim.state,code) < language.FLUENT:
        for word in language.TOKEN.findall(text.lower()):
            if word in language.meanings() and not language.knows(sim.state,code,word):
                ok, message = language.check(sim,code,word,42-3*rank,"listening")
                if ok:
                    sim._message(message)
                break


def _say(sim, npc, audible, tone, emoji, delay=0, duration=3):
    inside = sim.interiors.player_presence()
    name = npc.name if npc.uid in sim.state.introduced_npcs else "Nearby voice"
    verb = {"shout": " shouts", "whisper": " whispers", "pain": " cries out"}.get(tone, "")
    sim._message(f'{name}{verb} · “{audible}”')
    return Speech(npc.uid, audible, inside.space_id if inside else "",
                  sim.clock.minute + duration + delay, tone, emoji, duration)


def speak(sim, npc, text, *, tone="normal", emoji=""):
    """A witnessed utterance, evaluated once on the command path, never on redraw."""
    if not getattr(sim,"interiors",None) or not getattr(sim,"stealth",None):
        return False  # A partial simulation cannot establish an audible path.
    now, state = sim.clock.minute, sim.state
    if not text or not npc.alive or npc.hp <= 0 or trauma.blackout(state.player_wounds, now):
        return False
    inside = sim.interiors.player_presence()
    actor = state.interior_actors.get(npc.uid)
    rank = partial(power, state, "listening")
    reach, full = {"shout": (16, 7), "pain": (13, 5), "whisper": (5, 2)}.get(tone, (10, 4))
    reach += rank("reach")*.5 + (rank("hush")*.5 if tone == "whisper" else 0)
    full += rank("focus")*.25 + .16*skills.bonus(sim,"listening")
    if inside:
        from .surroundings import through_room
        from .interior_state import UNIT
        if not actor or actor.space_id != inside.space_id:
            return False
        distance = hypot(inside.x-actor.x,inside.y-actor.y) / UNIT
        plan = sim.interiors.current_plan()
        if distance > reach or not plan or not through_room(plan,(inside.x,inside.y),(actor.x,actor.y)):
            return False
    else:
        p = sim.player_pos
        if actor or p.z != npc.z:
            return False
        distance = hypot(p.x+state.player_fx-npc.x-npc.fx, p.y+state.player_fy-npc.y-npc.fy)
        if distance > reach or not sim.stealth.visible_from(p,WorldPos(npc.x,npc.y,npc.z),{}):
            return False
    roll = hash_u64(sim.seed, "listening.call.v1", now, npc.uid, text)
    words = language.translate(state, language.native(state,npc), text)
    clarity = 100 if distance <= full else max(7,100-round(95*(distance-full)/(reach-full)))
    audible, _ = fragments(words,clarity,roll%100,rank)
    rows = [r for r in getattr(sim,"heard_speech",()) if r.until > now and r.uid != npc.uid]
    sim.heard_speech = (*rows[-3:], _say(sim,npc,audible,tone,emoji))
    return True


def pain(sim, npc, damage):
    if damage > 0 and npc.hp > 0 and not trauma.blackout(npc.wounds,sim.clock.minute):
        if any(r.uid == npc.uid and r.tone == "pain" and r.until > sim.clock.minute
               for r in getattr(sim,"heard_speech",())):
            return
        speak(sim,npc,"Agh!" if damage < 10 else "Help! I’m hurt!",tone="pain",emoji="pain")


def sample(sim, elapsed=1, *, waiting=False):
    """One exchange at a crossed boundary. Long waits hear only the last one."""
    now, state = sim.clock.minute, sim.state
    slot = now // PERIOD
    if (slot == (now-elapsed)//PERIOD or not getattr(state,"npcs",None)
            or sim.combat_active() or trauma.blackout(state.player_wounds, now)):
        return
    rank = partial(power, state, "listening")
    skill = skills.bonus(sim,"listening")
    reach = 10 + skill*.25 + rank("reach")*.5
    if state.player_stealth_mode:
        reach += rank("shadow")*.5
    if now%1440 < 360 or now%1440 >= 1200:
        reach += rank("night")*.5
    inside = sim.interiors.player_presence()
    voices = nsmallest(MAX_VOICES, _voices(sim,reach+rank("hush")*.5,inside),
                       key=lambda v: (v.distance,v.npc.uid))
    if inside and slot%3!=0:
        from .taverns import on_duty
        keeper = next((v.npc for v in voices if on_duty(sim,v.npc)),None)
        if keeper:
            patrons = [v.npc for v in voices if v.npc is not keeper]
            gossip = bool(patrons and slot%3==1)
            if gossip:
                patron = patrons[(slot//3)%len(patrons)]
                if patron.thirst>45:
                    line = f"{patron.name} looks parched. Pass a cup down, would you?"
                elif patron.hunger>45:
                    line = f"Save a plate for {patron.name}. They’ve come in hungry."
                else:
                    occupation = patron.occupation.replace("_"," ")
                    line = f"See {patron.name}? A {occupation} always has a story to trade."
                tone = "whisper"
            else:
                line = ("Who’s ready for a refill?", "Empty cups back to the counter, please!",
                        "A room for the night? Ask me before you go upstairs.",
                        "Mind the foam. Give it a moment to settle.",
                        "If you’re playing dice, keep them out of the stew.",
                        "Last one to the bar gets to carry the tray!")[(slot//3)%6]
                tone = "normal"
            if speak(sim,keeper,line,tone=tone):
                if gossip and "…" not in sim.heard_speech[-1].text and language.level(
                        state,language.native(state,keeper)) >= language.FLUENT:
                    from .moodlets import remember
                    remember(state,"gossip",now)
                return
    # Give a lone keeper a voice too. Rotate through the nearest counters,
    # leaving two slots between pitches for conversations in a busy district.
    if slot % 3 == 0:
        traders = [v.npc for v in voices if v.npc.occupation == "merchant"][:6]
        for index in range(len(traders)):
            rotation = slot // 3
            npc = traders[(rotation+index) % len(traders)]
            line = town_talk.hawker(sim, npc, rotation // len(traders))
            if line and speak(sim, npc, line, tone="shout", emoji="coin"):
                return
    if slot % 3 == 1 and inside:
        from . import potters
        if potters.demonstration(sim,voices,slot):
            return
    if len(voices) < 2:
        return
    roll = hash_u64(sim.seed, "listening.pair.v1", slot)
    pair = _pair(sim, inside, voices, roll)
    if not pair:
        return
    a, b = pair
    roll = hash_u64(sim.seed, "listening.topic.v1", slot, a.npc.uid, b.npc.uid)
    exchange = town_talk.exchange(sim, a.npc, b.npc, roll)
    if exchange.private:
        reach += rank("hush")*.5 - 2
    still = waiting or getattr(sim,"_movement_rate",STANDING_RECOVERY) == STANDING_RECOVERY
    clarity = 2*rank("pause" if still else "stride")
    if inside:
        clarity += 2*rank("room")
    elif sim.player_pos.z == 0:
        weather = sim.environment.weather.at(now,sim.player_pos.x,sim.player_pos.y)
        if weather.get("rain",0):
            clarity += 3*rank("rain")-min(18,weather["rain"]*3)
    if len(voices) >= 4:
        clarity += 3*rank("crowd")-8
    if exchange.topic and exchange.topic != "roads":
        clarity += 3*rank(exchange.topic)
    code = language.native(state,a.npc)
    if code != language.native(state,b.npc):
        code = language.TRADE
    # The listener may be standing next to either end of a four-tile exchange.
    full = MAX_GAP + 1 + .16*skill + .25*rank("focus")
    heard = []
    lines = (exchange.question, exchange.reply)
    if exchange.follow_up and all(v.distance <= reach for v in pair):
        lines += exchange.follow_up
    duration = 2 if len(lines) == 4 else 3
    for index, text in enumerate(lines):
        voice = pair[index % 2]
        if voice.distance > reach:
            continue
        clear = (100 if voice.distance <= full else
                 max(7,100+clarity-round(95*(voice.distance-full)/(reach-full))))
        audible, percent = fragments(language.translate(state,code,text), clear, roll%100, rank)
        # Keep the two turns separate over their heads, even shoulder to shoulder.
        tone = "whisper" if exchange.private else "shout" if text.endswith("!") else "normal"
        emoji = "?" if audible.endswith("?") else "!" if audible.endswith("!") else ""
        heard.append(_say(sim,voice.npc,audible,tone,emoji,duration*len(heard),duration))
        if index == 1 and language.level(state,code) >= language.FLUENT:
            _remember(state, exchange.topic, audible, percent, rank)
    if heard:
        sim.heard_speech = tuple(heard)
        skills.practice(sim, "listening")
        if len(heard)>=2 and all("…" not in row.text for row in heard):
            _study(sim, code, exchange.reply, rank("accent"))
