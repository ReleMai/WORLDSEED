"""Attack choices and their read-only combat forecasts. One beat is 100 timing units."""
from collections import Counter
from dataclasses import dataclass, field, replace

from worldseed.entities.components import Inventory, Vitals
from . import arrows, combat_perks, gear_slots, trauma
from .state import CreatureState


@dataclass(frozen=True)
class Move:
    name: str
    motion: str
    kind: str
    power: int
    aim: int
    delay: int
    penetration: int = 0
    stun: bool = False
    projectile: bool = False


JAB = Move('Jab', 'jab', 'blunt', 100, 10, 100, stun=True)
MOVES = {
    'fist': (JAB, Move('Cross', 'swing', 'blunt', 162, -4, 140, stun=True),
             Move('Heel kick', 'kick', 'crush', 216, -13, 178)),
    'sword': (Move('Swipe', 'swing', 'cut', 117, 3, 125), Move('Stab', 'thrust', 'pierce', 103, 0, 110, 6),
              Move('Hilt strike', 'jab', 'blunt', 72, 8, 100, stun=True)),
    'knife': (Move('Stab', 'thrust', 'pierce', 120, 1, 105, 3), Move('Slice', 'swing', 'cut', 94, 9, 100)),
    'axe': (Move('Swipe', 'swing', 'cut', 111, 4, 120), Move('Chop', 'overhead', 'cut', 190, -10, 178, 4)),
    'spear': (Move('Lunge', 'thrust', 'pierce', 128, 0, 134, 5),
              Move('Haft strike', 'swing', 'blunt', 82, 6, 109, stun=True)),
    'club': (Move('Bash', 'swing', 'blunt', 102, 5, 114, 1, True),
             Move('Crush', 'overhead', 'crush', 171, -6, 166, 5)),
    'pick': (Move('Hook', 'swing', 'pierce', 105, 2, 117, 4),
             Move('Spike', 'overhead', 'pierce', 169, -9, 164, 9)),
}
STYLES = {'Normal': (0,100,0), 'Precise': (17,95,29), 'Aggressive': (-12,139,14)}


def weapons(sim):
    inv = sim.entities.get(sim.player_id, Inventory)
    weapon = sim.combat.readied_weapon(inv)
    return [weapon.id, ''] if weapon else ['']


def moves(sim, weapon, actor='player'):
    from . import party
    if actor == "player":
        weapon = arrows.loaded(sim.state, weapon)
    if weapon is None:
        rows = MOVES['fist']
    else:
        kind = weapon.weapon_class
        if not kind:
            kind = next((k for k in MOVES if k in weapon.id), 'knife' if weapon.damage_type=='cut' else 'club')
        rows = MOVES.get({'staff':'club','javelin':'spear'}.get(kind,kind), ())
        if weapon.range>1:
            rows += (Move('Throw' if weapon.throwable else 'Shoot','shot',weapon.damage_type,
                          115,0,131,4,weapon.damage_type=='blunt',True),)
        if not rows:
            rows = MOVES['club']
    name = party.specialty_name(sim,actor,weapon)
    if name:
        base = rows[0]
        rows += (replace(base,name=name,power=base.power+25,aim=base.aim+8,penetration=base.penetration+3),)
    if actor == "player":
        rows += tuple(combat_perks.extra_moves(sim.state, weapon))
        if weapon and weapon.ammo_item in arrows.STACKS and weapon.damage_type == "blunt":
            rows = tuple(replace(m, kind="blunt", stun=True) if m.projectile else m for m in rows)
    return rows


def distance(sim, target):
    actors=getattr(sim.state,"interior_actors",{})
    if "player" in actors and target.uid in actors:
        a,b=actors["player"],actors[target.uid]
        if a.space_id!=b.space_id:return 999
        return max(1,round(((a.x-b.x)**2+(a.y-b.y)**2)**.5/1000))
    return abs(target.x-sim.player_pos.x)+abs(target.y-sim.player_pos.y)


def anatomy(sim, target):
    if isinstance(target,CreatureState):
        return tuple(sim.registry.species[target.species_id].body) or ('torso',)
    return ('chest', 'abdomen') + tuple(p for p in trauma.REGIONS if p not in ('chest','abdomen'))


def npc_weapon(sim, actor):
    for slot in ('sidearm','hand'):
        item = sim.registry.items.get(actor.equipment.get(slot))
        if item and item.weapon_damage and actor.inventory.get(item.id,0)>0:
            return item
    return None


def armor_at(sim, target, part):
    if isinstance(target,CreatureState):
        species=sim.registry.species[target.species_id]
        return combat_perks.natural_armor(species,part)
    group=trauma.armor_group(part)
    return sum(item.armor for slot,iid in target.equipment.items()
               if (item:=sim.registry.items.get(iid)) and gear_slots.protects(slot,part,group,item))


@dataclass(frozen=True)
class Forecast:
    hit: int
    damage: int
    dodge: int
    armor: int
    stamina: int
    delay: int
    reach: int
    ticks: int
    effects: Counter = field(default_factory=Counter, hash=False)


WEAPON_SKILLS = {"sword":"swords","axe":"axes","knife":"knives","staff":"staves",
                 "spear":"spears","javelin":"spears","club":"clubs","pick":"war_picks",
                 "bow":"archery","sling":"slings","thrown":"throwing"}


def techniques(weapon, projectile, style):
    if not weapon:
        key="unarmed"
    elif projectile and weapon.throwable:
        key="throwing"
    else:
        key=WEAPON_SKILLS.get(weapon.weapon_class)
        if not key:
            key=next((v for k,v in WEAPON_SKILLS.items() if k in weapon.id),
                     "knives" if weapon.damage_type=="cut" else "clubs")
    yield key
    if projectile:yield "marksmanship"
    if style=="Precise":yield "precision"
    if style=="Aggressive":yield "power_attacks"


def training_bonus(sim,weapon,projectile,style):
    from .skills import bonus
    return min(6,(1+sum(bonus(sim,k) for k in techniques(weapon,projectile,style)))//2)


def train(sim,weapon,projectile,style,hit):
    from .skills import practice
    for key in techniques(weapon,projectile,style):
        practice(sim,key,4 if hit else 2)
    practice(sim,"hunting" if projectile else "melee",2)


def forecast(sim,target,weapon,move,part,style):
    from . import party
    state=sim.state
    if move.projectile:
        weapon = arrows.loaded(state, weapon)
    vit=sim.entities.get(sim.player_id,Vitals)
    skill=sim.player_skill('hunting' if move.projectile else 'melee')
    skill+=party.specialty_bonus(sim,'player',weapon)
    skill+=training_bonus(sim,weapon,move.projectile,style)
    speed=sim.player_attribute('agility')
    aim,power,extra=STYLES[style]
    dist=distance(sim,target)
    mods=combat_perks.effects(state,target,weapon,move,part,style,dist,vit.stamina)
    fatigue=max(0,max(0,35-vit.stamina)//2-2*mods["fatigue"])
    recovery=2*mods["tempo"]+(3*mods["pace"] if dist<=3 else 0)
    delay=max(100,min(199,move.delay+extra+fatigue-(speed-5)*2-skill-recovery))
    cost=max(1,(weapon.stamina_cost if weapon else 4)*delay//100 + (3 if style=='Aggressive' else 0)
             - mods["thrift"])
    from .pack_load import stamina_cost
    cost=stamina_cost(state,cost)
    reach=(weapon.range if move.projectile else weapon.reach) if weapon else 1
    if move.motion=='jab':reach=1
    small=part in ('head','neck') or part.endswith(('hand','foot'))
    accuracy=68+2*speed+skill*3+aim+move.aim+(weapon.accuracy if weapon else 0)
    accuracy+=combat_perks.accuracy_bonus(mods,vit.stamina)
    accuracy-= (20 if small else 0 if part in ('chest','torso','abdomen') else 9)
    accuracy-=sim.combat.arm_injury_penalty()//2+max(0,35-vit.stamina)//2
    if move.projectile:
        accuracy+=sim.player_attribute('perception')-3*max(0,dist-1)
    if isinstance(target,CreatureState):
        sp=sim.registry.species[target.species_id]
        dodge=sp.speed*4+min(8,target.stamina//20)-target.pain//5
    else:
        dodge=8+2*target.skills.get('melee',0)+target.skills.get('athletics',0)-target.pain//5-target.rest//12
    dodge=max(0,min(48,dodge+(delay-120)//8)-2*mods["feint"])
    armor=armor_at(sim,target,part)
    base=weapon.weapon_damage if weapon else 4
    if weapon and sim.combat.artifact_system:
        base=max(1,base*sim.combat.artifact_system.damage_percent(weapon.id)//100)
    base+=skill//2+max(0,sim.player_attribute('strength')-4)//2
    multiplier=150 if part in ('neck','head') else 86 if small else 100
    damage=max(1,base*power*move.power*multiplier//1000000-max(0,armor-move.penetration-mods["pierce"])//3)
    damage+=combat_perks.damage_bonus(mods,armor,target.hp)
    return Forecast(max(5,min(98,accuracy-dodge)),damage,dodge,armor,cost,delay,reach,
                    (state.tactical_tempo+delay)//100,mods)
