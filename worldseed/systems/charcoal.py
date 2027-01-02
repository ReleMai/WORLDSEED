"""One wood charge per physical stack. There is no charcoal until someone shovels."""
from array import array

from worldseed.core import daylight
from worldseed.entities.components import Inventory
from . import gear_slots, meal_quality, ore_quality, skills
from .state import pos_key

STACK = "core:charcoal_stack"
BIN = "core:coal_bin_piece"
SPADE = "core:root_lifting_spade"
WOOD = "core:wood"
FUEL = "core:charcoal"
WOOD_COST = 4
YIELD = 3
BURN_MINUTES = 360


def valid(raw):
    stacks=raw.get("charcoal_stacks",{})
    if not isinstance(stacks,dict):
        return False
    for uid,row in stacks.items():
        if not isinstance(row,dict) or set(row)!={"owner","wood_grade","started"}:
            return False
        if any(not isinstance(v,str) or not 0<len(v)<=512 for v in (uid,row["owner"])):
            return False
        if type(row["wood_grade"]) is not int or not 0<=row["wood_grade"]<=100:
            return False
        if type(row["started"]) is not int or row["started"]<0:
            return False
        if uid.startswith("stack:"):
            structure=raw.get("structures",{})
            if not isinstance(structure,dict):
                return False
            physical=structure.get(uid[6:])
            if (not isinstance(physical,dict) or physical.get("structure_id")!=STACK
                    or physical.get("owner")!=row["owner"]):
                return False
    return True


def reference(wood_grade,shovel_quality,skill):
    return (5*wood_grade+25*shovel_quality+25*skill+5)//10


def quality(wood_grade,shovel_quality,skill):
    values=(max(0,min(100,wood_grade)),max(1,min(10,shovel_quality)),max(0,min(10,skill)))
    fn=getattr(daylight.native(),"ws_charcoal_v1",None)
    return daylight._batch(fn,1,array("i",values))[0] if fn else reference(*values)


def load(state,uid,owner,wood_grade,minute):
    if uid in state.charcoal_stacks or not 0<=wood_grade<=100:
        return False
    state.charcoal_stacks[uid]=dict(owner=owner,wood_grade=wood_grade,started=minute)
    return True


def ready(state,uid,minute):
    stack=state.charcoal_stacks.get(uid)
    return bool(stack and minute-stack["started"]>=BURN_MINUTES)


def yard_uid(cell):
    if getattr(cell,"fixture_piece_id","")==BIN:
        return cell.fixture_piece_uid
    if getattr(cell,"structure_piece_id","")==BIN:
        return cell.structure_piece_uid
    return ""


def glowing(state,uid,minute):
    stack=getattr(state,"charcoal_stacks",{}).get(uid)
    return bool(stack and 0<=minute-stack["started"]<BURN_MINUTES)


def extract(state,uid,owner,shovel_quality,skill,minute):
    if not ready(state,uid,minute) or shovel_quality<1 or state.charcoal_stacks[uid]["owner"]!=owner:
        return 0,0
    grade=quality(state.charcoal_stacks[uid]["wood_grade"],shovel_quality,skill)
    del state.charcoal_stacks[uid]
    return YIELD,grade


def progress(state,uid,minute):
    batch=state.charcoal_stacks.get(uid)
    if not batch:
        return "Load four wood and cover the stack"
    left=max(0,batch["started"]+BURN_MINUTES-minute)
    if not left:
        return f"Shovel {YIELD} charcoal · Spade required"
    return f"Wood Q{batch['wood_grade']} · Burning {100-left*100//BURN_MINUTES}% · {left} min left"


def tend(sim,cmd):
    p,target=sim.player_pos,cmd.target
    if (cmd.actor!=sim.player_id or sim.interiors.player_presence() or p.z or target.z
            or abs(p.x-target.x)+abs(p.y-target.y)>1):
        return "Stand beside a surface charcoal stack.",0
    key=pos_key(target.x,target.y,target.z)
    structure=sim.state.structures.get(key)
    if not structure or structure.structure_id!=STACK or structure.owner!="player":
        return "Choose your own charcoal stack.",0
    inv=sim.entities.get(sim.player_id,Inventory)
    uid,minute="stack:"+key,sim.clock.minute
    if cmd.action=="load" and uid not in sim.state.charcoal_stacks:
        if inv.count(WOOD)<WOOD_COST:
            return f"Bring {WOOD_COST} wood to cover a stack.",0
        grade=sum(q*n for q,n in ore_quality.runs(sim.state,"player",WOOD,WOOD_COST))//WOOD_COST
        load(sim.state,uid,"player",grade,minute)
        inv.remove(WOOD,WOOD_COST)
        meal_quality.move(sim.state,{WOOD:WOOD_COST},"player")
        return f"Stack covered · wood Q{grade}. Return after six hours with a spade.",10
    if cmd.action=="shovel" and ready(sim.state,uid,minute):
        if not inv.count(SPADE):
            return "Bring a spade to shovel the finished charcoal.",0
        from .pack_load import refusal
        if reason := refusal(sim,{FUEL:YIELD}):
            return reason,0
        shovel=sim.registry.items[SPADE]
        rating=gear_slots.tool_rating(sim.state,sim.registry,shovel,shovel.quality("dig"))
        count,grade=extract(sim.state,uid,"player",rating,sim.player_skill("forestry"),minute)
        if not count:
            return "The stack is unavailable.",0
        sim.combat.ready_weapon(SPADE,inv)
        inv.add(FUEL,count)
        meal_quality.mark(sim.state,"player",FUEL,count,grade)
        skills.practice(sim,"forestry",6)
        sim.crafting.sync_discoveries(inv)
        return f"Shovelled {count} charcoal · Q{grade}. Ready for the smithy.",5
    return progress(sim.state,uid,minute),0
