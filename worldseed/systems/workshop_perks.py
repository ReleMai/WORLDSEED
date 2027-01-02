"""Pinned workshop paths, keyed to individual recipes and their real products."""
import json
from collections import defaultdict
from dataclasses import replace

from worldseed.config import DATA_DIR
from worldseed.core.rng import hash_u64
from .skill_catalog import ATTRIBUTES


def _name(key):
    return key.split(':')[-1].removeprefix('craft_').replace('_',' ')


def _describe(rule, args, product, label):
    first = _name(args[0]) if args else ''
    if rule == 'pattern':
        return label, f"Learn {label}. Reduce this order's time by 1% per rank."
    if rule == 'swap':
        other = _name(args[1])
        return f"{other.title()} alternative", (f"If short of {first}, use {other} instead for this pattern. "
                                                  "Each rank replaces up to one missing unit.")
    if rule == 'trim':
        return f"Save {first}", f"Save one {first} per batch, up to one batch per rank. Always use at least one."
    if rule == 'stock':
        return "Close fitting", f"Need one fewer unit of {first} per rank. Retain at least half the original stock."
    if rule == 'jig':
        return f"{first.title()} jig", f"Lower the required {first} tool quality by one. Reduce time by 1% per rank."
    if rule == 'portable':
        return "Lap work", "Work without a bench on this pattern. Pack up 1% faster per rank."
    if rule == 'link':
        return f"Study {first}", f"Learn {_name(args[0])} and work 2% faster per rank on that related pattern."
    if rule == 'fit':
        return "Tailored fit", f"While wearing or wielding {product}, gain +1 {ATTRIBUTES[args[0]][0]} at ranks 1, 6 and 12."
    if rule == 'purity':
        return "Skim the melt", f"Increase the purity of this {product} batch by one per rank before grading."
    if rule == 'care':
        return "Preventive care", f"Slow wear of {product} in your hands by adding 4 durability per rank."
    if rule == 'grade':
        return "Maker’s mark", f"Add up to 2 quality per rank to new {product} equipment."
    if rule == 'finish':
        return "Fine finish", "Improve the material grade in the finished piece by one per rank."
    if rule == 'yield':
        return "Second piece", f"Gain a 4% chance per rank to finish an extra unit of {product} from a paid order."
    if rule == 'slag':
        return "Slag recovery", "Salvage one metal scrap from a smelted bloom, with a 5% chance per rank of a second."
    if rule == 'dry':
        return "Dry at the fire", "Use the heat of this job to dry your clothes by two points per rank."
    if rule == 'heat':
        return "Bank the fire", "Warm up by one point per rank while working at the furnace if chilled."
    if rule == 'steady':
        return "Steady hands", "Recover two stamina per rank after finishing this order."
    if rule == 'market':
        return "Guild contract", f"Sell {product} to a town for up to 1% more per rank, within the trading limit."
    if rule == 'rhythm':
        return "Working rhythm", "When tired or wounded, finish this job 2% faster per rank."
    if rule == 'batch':
        return "Production run", "Cut the time for each batch after the first by 3% per rank."
    action,effect = {
        'rations':('Trail ration','restore two extra stamina'),
        'protein':('Hearty meal','digest two extra protein'),
        'refresh':('Light serving','quench two more thirst'),
        'feast':('Comfort food','relieve one pain'),
    }[rule]
    return action, f"Eat {product} to {effect} per rank."


# All rows have a fixed place in the save. Reordering them requires a migration.
PATHS = json.loads((DATA_DIR/'workshop_talents.json').read_text(encoding='utf-8'))
TREES = {}
BY_RECIPE = defaultdict(list)
BY_PRODUCT = defaultdict(list)
TEACH = {}
ICONS = {}


# Extend the existing grade stars so earned ranks and their save slots survive.
NAMING = {"bladesmithing": ("1_grade", "Named weapons"),
          "armorsmithing": ("0_grade", "Named armor")}


def _compile():
    for skill,paths in PATHS.items():
        result = []
        for branch,(rid,label,product,perks) in enumerate(paths):
            nodes = []
            for rule,*args in [['pattern'],*perks]:
                tag = f"{branch}_{rule}"
                title,effect = _describe(rule,args,_name(product),label)
                if skill in NAMING and tag == NAMING[skill][0]:
                    title = NAMING[skill][1]
                    effect = ("At skill 5+, a Q70+ final quench may earn a name. "
                              "Skill, quality and talent ranks improve the odds. " + effect)
                nodes.append((title,effect,tag))
                target = args[0] if rule == 'link' else rid
                if rule in ('pattern','link'):
                    TEACH[skill,tag] = target
                if rule in ('fit','care','market','rations','protein','refresh','feast'):
                    BY_PRODUCT[product].append((skill,tag,rule,args))
                else:
                    BY_RECIPE[target].append((skill,tag,rule,args))
                ICONS[skill,tag] = product
            result.append((label,tuple(nodes)))
        TREES[skill] = tuple(result)


_compile()


def teach(crafting,node):
    rid = TEACH.get((node.skill,node.tag))
    if not rid:
        return
    recipe = crafting.registry.recipes[rid]
    if recipe.knowledge:
        crafting.learn(recipe.knowledge)
    if rid not in crafting.state.player_discovered_recipes:
        crafting.record_recipe(rid)


def _active(state,rows):
    from .talents import power
    if not getattr(state,'player_talent_tree',None):
        return
    for skill,tag,rule,args in rows:
        rank = power(state,skill,tag)
        if rank:
            yield rule,args,rank


def effects(state,rid):
    return _active(state,BY_RECIPE.get(rid,()))


def rank_for(state,rid,kind):
    return max((rank for rule,_,rank in effects(state,rid) if rule==kind), default=0)


def product_rank(state,iid,kind):
    return max((rank for rule,_,rank in _active(state,BY_PRODUCT.get(iid,())) if rule==kind),default=0)


def fit(state,key):
    bonus = 0
    if not getattr(state,'player_talent_tree',None):
        return 0
    for iid in set(getattr(state,'player_equipment',{}).values()):
        for rule,args,rank in _active(state,BY_PRODUCT.get(iid,())):
            if rule=='fit' and args[0]==key:
                bonus = max(bonus,1+int(rank>=6)+int(rank>=12))
    return bonus


def requirements(state,recipe,inv,batches=1):
    """A temporary bill of materials. Keep the definition and reserved tools intact."""
    if not getattr(state,'player_talent_tree',None) or recipe.id not in BY_RECIPE:
        return recipe
    changes = {}
    for rule,args,rank in effects(state,recipe.id):
        if rule=='portable' and recipe.station=='core:workbench':
            changes['station'] = None
        elif rule=='jig':
            key = args[0]
            tools = changes.setdefault('tool_qualities',dict(recipe.tool_qualities))
            if key in tools:
                tools[key] = max(0,recipe.tool_qualities[key]-1)
        elif rule=='stock':
            key = args[0]
            stock = changes.setdefault('input_tags',dict(recipe.input_tags))
            count = recipe.input_tags[key]
            stock[key] = min(stock[key],max((count+1)//2,count-rank*batches))
        elif rule=='trim':
            key = args[0]
            needs = changes.setdefault('inputs',dict(recipe.inputs))
            needs[key] = min(needs[key],max(batches,recipe.inputs[key]-min(rank,batches)))
    # An intentional substitution is only used if the standard material is missing.
    for rule,args,rank in effects(state,recipe.id):
        if rule!='swap':
            continue
        base,other = args
        needs = changes.setdefault('inputs',dict(recipe.inputs))
        gap = needs.get(base,0)-max(0,inv.count(base)-recipe.catalysts.get(base,0))
        if 0 < gap <= rank and inv.count(other)>=gap+needs.get(other,0)+recipe.catalysts.get(other,0):
            needs[base] -= gap
            if not needs[base]:
                del needs[base]
            needs[other] = needs.get(other,0)+gap
    return replace(recipe,**changes) if changes else recipe


def minutes(sim,rid,base,batches=1):
    if type(batches) is not int or batches<=0:
        return base
    if not getattr(getattr(sim,'state',None),'player_talent_tree',None):
        return base*batches
    savings = extra = 0
    for rule,args,rank in effects(sim.state,rid):
        if rule in ('pattern','portable','jig'):
            savings += rank
        elif rule=='link':
            savings += 2*rank
        elif rule=='rhythm':
            from worldseed.entities.components import Vitals
            if sim.state.player_wounds or sim.entities.get(sim.player_id,Vitals).stamina<50:
                savings += 2*rank
        elif rule=='batch':
            extra = max(extra,3*rank)
    from worldseed.config import MINUTES_PER_ACTION
    first = max(MINUTES_PER_ACTION,base*(100-min(45,savings))//100)
    return first + (batches-1)*max(MINUTES_PER_ACTION,first*(100-extra)//100)


def after_order(sim,recipe):
    from worldseed.entities.components import Vitals, Inventory
    vitals=sim.entities.get(sim.player_id,Vitals)
    inv=sim.entities.get(sim.player_id,Inventory)
    rid=recipe.id
    extra={}
    for rule,_,rank in effects(sim.state,rid):
        if rule=='heat':
            if vitals.body_temp < 50:
                vitals.body_temp=min(50,vitals.body_temp+rank)
        elif rule=='dry':
            vitals.wetness=max(0,vitals.wetness-2*rank)
        elif rule=='steady':
            vitals.stamina=min(100,vitals.stamina+2*rank)
        elif rule in ('yield','slag'):
            draw=hash_u64(sim.seed,'talent.workshop.v1',rid,sim.clock.minute,sim.turn,rule)%100
            if rule=='slag':
                extra['core:metal_scraps']=1+int(draw<5*rank)
            elif draw<4*rank:
                extra[next(iter(recipe.outputs))]=1
    for iid,n in extra.items():
        inv.add(iid,n)
        sim._message(f"Recovered {n} × {sim.registry.items[iid].name}.")
    if extra:
        sim.crafting.sync_discoveries(inv)


def eaten(state,vitals,iid):
    for rule,_,rank in _active(state,BY_PRODUCT.get(iid,())):
        if rule=='rations':
            vitals.stamina=min(100,vitals.stamina+2*rank)
        elif rule=='protein' and state.player_metabolism['stomach_ml']:
            state.player_metabolism['digest_protein']+=2*rank
        elif rule=='refresh':
            vitals.thirst=max(0,vitals.thirst-2*rank)
        elif rule=='feast':
            vitals.pain=max(0,vitals.pain-rank)
