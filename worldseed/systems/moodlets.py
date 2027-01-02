"""Read the same needs that drive simulation. Remember only timed transitions."""
from dataclasses import dataclass
from worldseed.core.daylight import mood_effects


@dataclass(frozen=True,slots=True)
class Mood:
    title: str
    icon: str
    cause: str
    vigor: int = 0
    charm: int = 0
    minutes: int = 0

    def description(self):
        effects = [f"{name} {value:+d}" for name,value in (("Vigor",self.vigor),("Charm",self.charm)) if value]
        if self.minutes:
            effects.append(f"{self.minutes} min")
        return self.cause+"  ·  "+"  ·  ".join(effects)


STORIES = {
    'chat': (90,Mood("A good conversation","heart","A friendly exchange",1,4)),
    'home': (1440,Mood("Keys of my own","key","Bought a building",5,4)),
    'win': (120,Mood("Still standing","sword","Won a fight",5,3)),
    'water': (45,Mood("Quenched","water","Had a drink",4)),
    'meal': (90,Mood("Full belly","bread","A satisfying meal",6,1)),
    'fond': (120,Mood("Butterflies","heart","A mutual spark",0,6)),
    'theft': (60,Mood("Caught red-handed","eye","Spotted stealing",-2,-6)),
    'grime': (240,Mood("Covered in grime","boot","Dirty work · use a washbasin",-1,-5)),
}


def remember(state, key, now):
    state.mood_until[key] = now + STORIES[key][0]


def valid(clocks):
    return isinstance(clocks,dict) and all(k in STORIES and type(v) is int and v>=0 for k,v in clocks.items())


def needs(v):
    hp = v.hp*100//max(1,getattr(v,"max_hp",100))
    if hp <= 40:
        yield Mood("Badly wounded","wound","Health at or below 40%",-12,-5)
    elif hp <= 85:
        yield Mood("Light wounds","wound","Health below 86%",-4)
    if v.thirst >= 70:
        yield Mood("Parched","water","Find drinking water",-8,-3)
    if v.hunger >= 65:
        yield Mood("Hollow stomach","bread","Find a meal",-6,-3)
    if getattr(v,"stamina",100)<21:
        yield Mood("Out of breath","boot","Catch your breath",-4,-3)
    if getattr(v,"rest",0)>=70:
        yield Mood("Dead tired","moon","Needs a place to sleep",-8,-3)
    if getattr(v,"wetness",0)>=50:
        yield Mood("Soaked","water","Dry beside a fire",-5,-1)
    if getattr(v,"body_temp",50)<30:
        yield Mood("Shivering","snow","Get warm",-8,-2)
    elif getattr(v,"body_temp",50)>70:
        yield Mood("Overheated","fire","Find shade",-7,-2)
    if getattr(v,"pain",0)>=35:
        yield Mood("In pain","wound","Tend your injuries",-4,-4)


def active(state,v,minute):
    result = list(needs(v))
    for key,until in getattr(state,"mood_until",{}).items():
        if until > minute and not (key=="meal" and v.hunger>40 or key=="water" and v.thirst>40):
            m = STORIES[key][1]
            result.append(Mood(m.title,m.icon,m.cause,m.vigor,m.charm,until-minute))
    return tuple(sorted(result,key=lambda m:-max(abs(m.vigor),abs(m.charm))))


def bonus(moods, axis):
    values = sorted((getattr(m,axis) for m in moods),key=abs,reverse=True)[:4]
    return mood_effects([values+[0]*(4-len(values))])[0] if values else 0


def company(npc,minute):
    yield from needs(npc)
    rel=npc.relationships.get("player",{})
    if rel.get("affection",0)>=15 and npc.age>=18:
        yield Mood("Fond of you","heart","A close bond",0,3)
    if rel.get("good_until",0)>minute:
        yield Mood("In good company","heart","Recent friendly talk",2,3)


def aftermath(sim,command,before):
    from worldseed.entities.components import Vitals
    v = sim.entities.try_get(sim.player_id,Vitals)
    if not v:
        return
    now = sim.clock.minute
    if v.hunger < before[0] and v.hunger <= 40:
        remember(sim.state,"meal",now)
    if v.thirst < before[1] and v.thirst <= 40:
        remember(sim.state,"water",now)
    if v.wetness >= 80:
        sim.state.mood_until.pop("grime",None)
