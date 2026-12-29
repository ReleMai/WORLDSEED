"""Effects that require a real, identified conversation or hostile exchange."""
from .progression import award
from worldseed.entities.components import Vitals


def power(state, skill, tag):
    from . import talents
    return talents.power(state, skill, tag)


def adjust(rel, key, amount):
    if amount:
        low = -100 if key in ("trust","affection") else 0
        rel[key] = max(low, min(100, rel.get(key, 0) + amount))


def introduce(state, npc):
    from . import language
    rel = npc.relationships["player"]
    for tag,key,scale in (("welcome","trust",1), ("faces","familiarity",2),
                          ("charm","affection",1), ("ease","fear",-2)):
        adjust(rel,key,scale*power(state,"conversation",tag))
    count = power(state,"conversation","hello")
    if count:
        code = language.native(state,npc)
        if language.level(state,code) < 100:
            words = state.player_vocabulary.setdefault(code,[])
            phrases = ("hello","name","friend","good","you","trade","learn","give","home","town","sun","day")
            fresh = [w for w in phrases if w not in words]
            words.extend(fresh[:min(count,max(0,language.MAX_WORDS-len(words)))])
            state.player_languages.setdefault(code,0)


def small_talk(sim,npc,topic):
    def p(tag):
        return power(sim.state,"conversation",tag)
    rel = npc.relationships["player"]
    if topic == "well":
        adjust(rel,"affection",p("concern"))
        adjust(rel,"trust",p("pain")*(npc.pain>0)+p("hungry")*(npc.hunger>=45))
        adjust(rel,"familiarity",p("thirst")*(npc.thirst>=45))
        adjust(rel,"fear",-2*p("comfort"))
    else:
        adjust(rel,"trust",p("trade")+p("customers")*(npc.occupation=="merchant"))
        adjust(rel,"affection",p("duty")*(npc.occupation=="guard"))
        adjust(rel,"familiarity",2*p("tools")*bool(npc.assigned_process_id))
        award(sim,p("vocation"))
    if rel.get("trust",0)>=25 or rel.get("affection",0)>=25:
        adjust(rel,"familiarity",p("old"))
    if rel.get("trust",0)<0:
        adjust(rel,"trust",p("bridges"))


def story_check(sim,npc,skill,dc):
    """One attempt daily. A learned pivot can open the other tactic once."""
    from . import skills
    state = sim.state
    rel = npc.relationships["player"]
    today = sim.clock.minute//1440
    bluff = skill=="lying"
    mark = 1 if bluff else 2
    prior = rel.get("story_attempts",3) if rel.get("last_bluff_day",-1)==today else 0
    pivot = power(state,"manipulation" if bluff else "lying","second") if prior else 0
    if prior & mark or (prior and not pivot):
        return None
    rel.update(last_bluff_day=today, story_attempts=prior|mark)
    def p(tag):
        return power(state,skill,tag)
    role = npc.occupation
    trust,like = rel.get("trust",0),rel.get("affection",0)
    if bluff:
        edge = (p("fresh")*(rel.get("familiarity",0)<=8) + p("watch")*(role=="guard")
                + p("guild")*(role=="merchant") + p("plain")*(not state.player_readied_weapon)
                + p("solo")*(not state.player_party) + p("suspicion")*("suspicious" in npc.traits)
                + p("heat")*(state.player_crime_heat.get(npc.settlement_id,0)>0)
                + p("dark")*(not 6<=sim.clock.minute//60%24<18)
                + p("greed")*("greedy" in npc.traits) + p("strain")*(trust<0))
    else:
        edge = (p("friend")*(like>0) + p("tired")*(npc.rest>=55) + p("pain")*(npc.pain>0)
                + p("busy")*bool(npc.assigned_process_id) + p("kind")*("kind" in npc.traits)
                + p("guard")*(role=="guard") + p("merchant")*(role=="merchant")
                + p("hungry")*(npc.hunger>=45) + p("unarmed")*(not state.player_readied_weapon)
                + p("trusted")*(trust>=10))
    die,mod,_ = skills.check(sim,skill,dc,npc.uid)
    mod += edge+pivot
    passed = die+mod>=dc
    if passed:
        delta = 3+p("trust")
        adjust(rel,"fear",-2*p("fear"))
        if bluff:
            delta += p("guard")*(role=="guard")+p("shop")*(role=="merchant")
            adjust(rel,"familiarity",2*p("known"))
            adjust(rel,"affection",p("alias"))
        else:
            delta += p("rivals")*(trust<0)
            adjust(rel,"familiarity",p("familiar"))
            adjust(rel,"affection",p("affection")+p("admirer")*int(max(trust,like)>=25)
                   + min(max(0,-like),p("courage")))
        award(sim,p("wins"))
    else:
        delta = min(0,-4+p("loss"))
        if bluff:
            award(sim,p("losses"))
    adjust(rel,"trust",delta)
    return die,mod,passed,rel.get("trust",0)-trust


def pressure(sim,npc,rel):
    state = sim.state
    def p(tag):
        return power(state,"intimidation",tag)
    armed = bool(state.player_readied_weapon)
    dark = not 6<=sim.clock.minute//60%24<18
    force = (p("armed" if armed else "bare")+p("party" if state.player_party else "alone")
             + p("night")*dark + p("guard")*(npc.occupation=="guard") + p("hurt")*(npc.hp<100)
             + p("wealth")*(npc.wealth>=20) + p("fear")*(rel.get("fear",0)>0)
             + p("bluff")*(state.player_crime_heat.get(npc.settlement_id,0)>0))
    demand = (8 + p("coin")+2*p("shop")*(npc.occupation=="merchant")+p("night_coin")*dark
              + p("armed_coin")*armed + 2*p("rich")*(npc.wealth>=50))
    fear = max(35,40+p("dread")+p("panic")*(not npc.equipment.get("hand"))-p("discipline"))
    return force, demand, fear


def parley_edge(sim,npc):
    state = sim.state
    def p(tag):
        return power(state,"persuasion",tag)
    rel = npc.relationships.get("player",{})
    return (p("voice")+p("guard")*(npc.occupation=="guard")+p("hurt")*(npc.hp<100)
            + p("group" if state.player_party else "alone")+p("known")*(npc.uid in state.introduced_npcs)
            + p("unarmed")*(not state.player_readied_weapon) + p("fear")*(rel.get("fear",0)>0)
            + 2*p("friends")*(rel.get("affection",0)>0))


def truce(sim,npc):
    def p(tag):
        return power(sim.state,"persuasion",tag)
    rel = npc.relationships.get("player",{})
    for key,tag in (("trust","amends"),("affection","friend")):
        adjust(rel,key,min(p(tag),max(0,-rel.get(key,0))))
    adjust(rel,"fear",-2*p("disarm"))
    vitals = sim.entities.get(sim.player_id,Vitals)
    vitals.stamina = min(100,vitals.stamina+2*p("breath"))
    vitals.pain = max(0,vitals.pain-p("calm"))
    award(sim,2*p("treaty"))
