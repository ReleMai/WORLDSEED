"""Read the same needs that drive simulation. Remember only timed transitions."""
from dataclasses import dataclass
from worldseed.core.daylight import mood_effects
from . import forge_impressions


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
    'gossip': (55,Mood("In the know","eye","Understood the innkeeper’s gossip",0,4)),
    'toast': (45,Mood("A little merry","ale","A drink in the taproom",-2,5)),
    'supper': (90,Mood("House special","bread","A meal at the inn",4,2)),
    'chat': (90,Mood("A good conversation","heart","A friendly exchange",1,4)),
    'home': (1440,Mood("Keys of my own","key","Bought a building",5,4)),
    'win': (120,Mood("Still standing","sword","Won a fight",5,3)),
    'water': (45,Mood("Quenched","water","Had a drink",4)),
    'meal': (90,Mood("Full belly","bread","A satisfying meal",6,1)),
    'fond': (120,Mood("Butterflies","heart","A mutual spark",0,6)),
    'theft': (60,Mood("Caught red-handed","eye","Spotted stealing",-2,-6)),
    'grime': (240,Mood("Covered in grime","boot","Dirty work · use a washbasin",-1,-5)),
    'centred': (90,Mood("In the groove","chalice","Steady on 18 or more rings",5,1)),
    'clay_hands': (60,Mood("Clay under my nails","slip","Shaped a vessel by hand",2)),
    'fired': (120,Mood("Sound as a bell","cup","Unloaded a sound pot",3,3)),
    'masterpiece': (180,Mood("Potter’s pride","vase","Fired a piece of 85+ quality",5,6)),
    'cracked': (60,Mood("A shelf of shards","shards","Found a crack after cooling",-3,-2)),
    **forge_impressions.stories(Mood),
}


def impression(state, key, now):
    # A new pull or unloading replaces the previous impression of that action.
    for group in (("centred","clay_hands"), ("fired","masterpiece","cracked"), *forge_impressions.GROUPS):
        if key in group:
            for old in group:
                state.mood_until.pop(old,None)
            remember(state,key,now)
            return
    raise ValueError("Unknown workshop impression")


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


def surroundings(place,v):
    if place.function=="inn":
        yield Mood("Among friends","ale","Inside the taproom",1,2)
        if place.near("tavern_counter"):
            yield Mood("At the bar","heart","Standing by the counter",0,2)
        if place.near("dice","gaming"):
            yield Mood("Feeling lucky","coin","A game within reach",1,2)
        if place.hour>=18 or place.hour<2:
            yield Mood("Evening revelry","moon","The taproom after sundown",2,3)
    if place.near("house_hearth","stone_hearth","fireplace","kiln","oven","forge","bonfire"):
        if place.temperature>64:
            yield Mood("Stifling heat","fire","Step away from the heat",-5,-1)
        elif place.temperature<46 or getattr(v,"wetness",0)>35:
            yield Mood("Thawing out","fire","Cold or damp beside a heat source",6)
    if place.near("bed","cot","pallet") and (getattr(v,"rest",0)>45 or getattr(v,"stamina",100)<40):
        yield Mood("Ready to turn in","moon","A bed close by",2)
    if place.near("pottery_wheel","potter_wheel"):
        yield Mood("Steady rhythm","clay","Close to a potter’s wheel",3)
    if place.function=="clinic" and place.near("bed","cot","medicine","medical") and v.hp<getattr(v,"max_hp",100):
        yield Mood("Help at hand","wound","Injured near clinic equipment",5,1)


def table_service(sim, item=None):
    from .surroundings import taproom
    if not taproom(sim.interiors.current_plan(),sim.interiors.player_presence()):
        return
    if item and "drink" in item.tags:
        if not {"fermented","distilled"}.intersection(item.tags):
            return
        key = "toast"
    else:
        key = "toast" if item and item.id=="core:grain_table_beer" else "supper"
    remember(sim.state,key,sim.clock.minute)


def burden(load):
    if load.band == "Light":
        return Mood("Light on my feet","stride","Carrying at most half my weight limit",2)
    if load.band == "Medium":
        return Mood("A balanced pack","pack",f"Medium load · {load.pace:.0%} walking speed",1)
    if load.mass > load.mass_limit:
        return Mood("Too much to carry","weight","Over the limit · store or drop some gear",-6,-2)
    return Mood("Too much to carry","weight",f"Heavy load · {load.pace:.0%} walking speed",-3)


def active(state,v,minute,*,load=None):
    from .surroundings import around
    result = list(needs(v))
    if load:
        result.append(burden(load))
    if place := around(state,v,minute):
        result.extend(surroundings(place,v))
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
