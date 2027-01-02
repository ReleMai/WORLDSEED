"""A single commission moves between physical fixtures and the player's tongs."""
from worldseed.entities.components import Inventory
from . import pottery, skills, cargo_state, meal_quality, smith_heat as heat
from .smith_shop import SMELTER, MOLD, FURNACE, ANVIL, TROUGH, TONGS, HAMMER, ARMOR_HAMMER
from .crafting_quality import retire_consumed_artifacts
from .artifacts import available_inventory_quantity
from . import smith_repair, moodlets, pack_load, smith_cast

STATIONS = {SMELTER:"Smelt ore · balance a charge",MOLD:"Cast ingots · work the mold",
            FURNACE:"Heat metal · tend the furnace",ANVIL:"Forge · patterns and hammering",
            TROUGH:"Quench · cool or finish work"}
STATIONS["core:forge_piece"] = STATIONS[FURNACE]
STOCK = {"core:iron_bloom":"core:iron","core:steel_billet":"core:steel",
         "core:copper_ingot":"core:copper","core:bronze_ingot":"core:bronze"}
IN_HAND = ("crucible","carry")
FUELS = ("core:coal","core:charcoal")
WAIT = {"mold":heat.SET_MINUTES,"fire":heat.FIRE_MINUTES}
GUIDE = {"crucible":"Carry the crucible to the ingot mold.",
         "rest":"Retrieve your crucible at the furnace with tongs and one fuel.",
         "mold":"Return to your mold to take the set ingots.",
         "fire":"Return to the furnace to lift your work.",
         "carry":"Carry the piece to an anvil, furnace or trough.",
         "anvil":"Return to your anvil to work or take the piece."}


def valid(raw):
    w = raw.get("smith_work",{})
    if not isinstance(w,dict) or not w:
        return w=={}
    if set(w)-{"fittings","fire_minutes","hot_uid","repair","casting"} != {"item","material","purity","quality","count","stage","uid","last","heat","shape",
                  "rid","damage","dipped"}:
        return False
    if "casting" in w and not smith_cast.valid(w):
        return False
    if "hot_uid" in w and (w["stage"]!="crucible" or not isinstance(w["hot_uid"],str)
                          or not 0<len(w["hot_uid"])<=256):
        return False
    if "fire_minutes" in w and (w["stage"]!="fire" or type(w["fire_minutes"]) is not int
                               or not 4<=w["fire_minutes"]<=8):
        return False
    if not all(isinstance(w[k],str) and len(w[k])<=256 for k in ("item","material","uid","stage","rid")):
        return False
    if "fittings" in w:
        from .smith_patterns import valid_fittings
        if not valid_fittings(w["rid"],w["fittings"]):
            return False
    if "repair" in w:
        if not smith_repair.valid(raw,w):
            return False
    elif w["item"] not in STOCK or w["material"]!=STOCK[w["item"]] or w["stage"] not in GUIDE:
        return False
    if type(w["dipped"]) is not bool or type(w["last"]) is not int or w["last"]<0:
        return False
    for key,lo,hi in (("quality",0,100),("purity",0,100),("count",1,64),("damage",0,99)):
        if type(w[key]) is not int or not lo<=w[key]<=hi:
            return False
    for key in ("heat","shape"):
        if not isinstance(w[key],list) or len(w[key])!=heat.SECTIONS or not all(
                type(n) is int and 0<=n<=100 for n in w[key]):
            return False
    if w["rid"] and (":" not in w["rid"] or w["stage"] in ("mold","crucible","rest")):
        return False
    if not w["rid"] and (any(w["shape"]) or w["damage"] or w["dipped"]):
        return False
    if w["stage"] in IN_HAND:
        return (not w["uid"] and raw.get("player_held_tool")==TONGS and
                not raw.get("player_readied_weapon") and isinstance(raw.get("player_equipment",{}),dict)
                and not raw.get("player_equipment",{}).get("offhand"))
    return bool(w["uid"])


def station(sim,uid):
    if sim.interiors.player_presence() is not None:
        plan = sim.interiors.current_plan()
        f = next((f for f in plan.furniture if f.uid==uid),None) if plan else None
        if f and f.piece_id in STATIONS and sim.interiors.furniture_use_status(uid)=="available":
            return FURNACE if f.piece_id=="core:forge_piece" else f.piece_id
    else:
        if uid.startswith("core:forge:"):
            p = sim.player_pos
            for f in sim.building._nearby_structures(p,2):
                if (f.structure_id=="core:forge" and f.z==p.z and max(abs(p.x-f.x),abs(p.y-f.y))<=2
                        and uid==f"core:forge:{f.x}:{f.y}:{f.z}" and not sim.building.damped_station(f)):
                    return FURNACE
        for piece in STATIONS:
            if uid in pottery.stations(sim,piece):
                return FURNACE if piece=="core:forge_piece" else piece
    return ""


def manual(state,recipe,preference="auto"):
    """Keep paid orders and legacy non-discovery simulations working."""
    if not recipe or not getattr(state,"player_crafting_discovery_enabled",False):
        return ""
    if recipe.id in getattr(state,"player_unfinished_crafts",{}):
        return ""
    if recipe.process in ("smelt_iron","smelt_copper","carburize_steel") or recipe.id in STOCK:
        return "Use the smelter, then pour the crucible into an ingot mold."
    if (recipe.station=="core:forge" and preference!="wood" or
            preference in ("bronze","iron","steel","copper")):
        from .smith_patterns import is_pattern
        if is_pattern(recipe):
            return "Heat an ingot in the furnace, then select this pattern at an anvil."
    return ""


def _blank(values,stage,uid,minute):
    return dict(values,stage=stage,uid=uid,last=minute,shape=[0]*heat.SECTIONS,rid="",
                heat=[100 if stage=="crucible" else 0]*heat.SECTIONS,damage=0,dipped=False)


def _return_stock(sim,inv,w):
    inv.add(w["item"],w["count"])
    for _ in range(w["count"]):
        sim.metallurgy._create_batch(w["item"],"player",w["material"],sim.registry.items[w["item"]].mass_g,25,
            {"core:iron":3,"core:steel":8}.get(w["material"],0),w["purity"],w["quality"],
            sim.clock.minute,["crucible cast"])
    sim.crafting.sync_discoveries(inv)


def can_grip(sim,inv):
    s = sim.state
    if not inv.count(TONGS):
        return "Bring blacksmithing tongs."
    if s.player_equipment.get("offhand") or s.carried_carcass or cargo_state.held(s) or cargo_state.pulling(s):
        return "Free both hands before using tongs."
    return ""


def requirements(sim,w,p):
    if p.locked:
        return p.locked
    if w["material"] not in p.materials:
        return "Needs " + " or ".join(m.split(":")[-1] for m in p.materials)
    inv=sim.entities.get(sim.player_id,Inventory)
    missing = []
    for iid,n in costs(w,p).items():
        short=n-available_inventory_quantity(sim.state,inv,iid)
        if short>0:
            missing.append(f"{short} {sim.registry.items[iid].name}")
    return "Need " + ", ".join(missing) if missing else ""


def costs(w,p):
    req = dict(p.costs)
    if p.units>1:
        req[w["item"]] = req.get(w["item"],0)+p.units-1
    return req


def fuel_grade(state,iid):
    grade=meal_quality.next_grade(state,"player",iid)
    return 50 if grade is None else grade


def _scrap_yield(registry,mass_g,quality,purity):
    """Round down to whole fragments. Never recover an entire charge."""
    iid="core:metal_scraps"
    count=mass_g*64//(100*registry.items[iid].mass_g)
    grade=max(1,(purity+quality)//2-10)
    return iid,count,grade


def recover_scraps(state,registry,inv,mass_g,quality,purity):
    iid,count,grade=_scrap_yield(registry,mass_g,quality,purity)
    if count:
        inv.add(iid,count)
        meal_quality.mark(state,"player",iid,count,grade)
    return count,grade


def salvage_fracture(sim,inv,w):
    # Only the metal is recoverable. Handles, bindings and other fittings are lost.
    stock_mass=sim.registry.items[w["item"]].mass_g*w["count"]
    iid,count,grade=_scrap_yield(sim.registry,stock_mass,w["quality"],w["purity"])
    carried=pack_load.deliver(sim,inv,iid,count,grade)
    sim.crafting.sync_discoveries(inv)
    if carried<count:
        return f"The work fractured. {carried} scraps packed, {count-carried} at your feet · Q{grade}."
    return f"The work fractured. Recovered {count} metal scraps · Q{grade}. Remelt at the smelter."


def operate(sim,cmd):
    from . import smith_patterns
    s,minute=sim.state,sim.clock.minute
    w=s.smith_work
    inv=sim.entities.get(sim.player_id,Inventory)
    action,uid,args=cmd.action,cmd.uid,cmd.payload
    if (cmd.actor!=sim.player_id or not all(isinstance(a,str) for a in (action,uid,cmd.item))
            or not isinstance(args,tuple) or len(args)>4096 or any(type(n) is not int for n in args)):
        return "Invalid workshop action.",0
    piece=station(sim,uid)
    if not piece:
        return "Move closer to a free smithing station.",0
    stage=w.get("stage","")
    if stage in IN_HAND and (s.player_held_tool!=TONGS or can_grip(sim,inv)):
        return "The load needs both hands and tongs.",0
    if stage and w["uid"] and w["uid"]!=uid:
        return GUIDE[stage],0
    if (result := smith_repair.operate(sim,cmd,piece,inv)) is not None:
        return result
    if action=="smelt" and not w and piece==SMELTER:
        from . import smelting
        if reason:=can_grip(sim,inv):
            return reason,0
        metal,msg=smelting.commit(sim,args)
        if not metal:
            return msg,0
        sim.combat.ready_weapon(TONGS,inv)
        s.smith_work=_blank(metal,"crucible","",minute+8)
        s.smith_work["hot_uid"]=uid
        return msg,8
    if action=="pour" and stage=="crucible" and piece==MOLD:
        return smith_cast.tick(sim,uid,w,args)
    if action=="wait" and stage in WAIT and piece=={"mold":MOLD,"fire":FURNACE}[stage]:
        left=max(0,w["last"]+w.get("fire_minutes",WAIT[stage])-minute)
        return "Ready to lift.",left
    if action=="collect" and stage=="mold" and piece==MOLD:
        if minute-w["last"]<heat.SET_MINUTES:
            return "Let the casting set first.",0
        if reason:=pack_load.refusal(sim,{w["item"]:w["count"]}):
            return reason,0
        _return_stock(sim,inv,w)
        moodlets.impression(s,"poor_bar" if w["quality"]<45 else "sound_bar",minute)
        s.smith_work={}
        return f"Collected {w['count']} × {sim.registry.items[w['item']].name} · {w['purity']}% pure. Bring one to the furnace.",1
    if action=="rest" and piece==FURNACE and stage=="crucible":
        w.pop("hot_uid",None)
        w.update(stage="rest",uid=uid,heat=heat.heat(w,minute),last=minute)
        sim.combat.clear_ready_weapon()
        return "Crucible set down. Fetch coal or charcoal for a fresh heat.",1
    if action=="heat" and piece==FURNACE and stage in ("","carry","crucible","rest"):
        if stage=="rest" and (reason:=can_grip(sim,inv)):
            return reason,0
        if not w and (cmd.item not in STOCK or inv.count(cmd.item)<1):
            return "Choose an ingot from your pack.",0
        if args and args not in ((0,),(1,)):
            return "Choose one furnace fuel.",0
        fuel=FUELS[args[0]] if args else next((f for f in FUELS if inv.count(f)),FUELS[0])
        duration=heat.firing_time(fuel_grade(s,fuel))
        if not inv.remove(fuel,1):
            return "Bring one coal or charcoal to fire the furnace.",0
        meal_quality.move(s,{fuel:1},"player")
        if stage in ("crucible","rest"):
            sim.combat.ready_weapon(TONGS,inv)
            w.update(stage="crucible",uid="",hot_uid=uid,heat=[100]*heat.SECTIONS,last=minute+duration)
            if "casting" in w:
                w["casting"].update(ticks=0,rest=0,stroke=0)
            moodlets.impression(s,"fresh_heat",minute)
            return "Crucible molten again. Carry it to the mold.",duration
        if not w:
            inv.remove(cmd.item,1)
            b=sim.metallurgy._take_batch(cmd.item,"player")
            w=_blank(dict(item=cmd.item,count=1,material=STOCK[cmd.item],purity=b.purity,
                          quality=b.quality),"fire",uid,minute)
            s.smith_work=w
        w.update(stage="fire",uid=uid,heat=heat.heat(w,minute),last=minute,fire_minutes=duration)
        if stage=="carry":
            sim.combat.clear_ready_weapon()
        return f"Furnace lit. The charge will glow in {duration} minutes.",1
    if action=="lift" and (stage,piece) in (("fire",FURNACE),("anvil",ANVIL)):
        if reason:=can_grip(sim,inv):
            return reason,0
        if stage=="fire" and minute-w["last"]<w.get("fire_minutes",heat.FIRE_MINUTES):
            return "Give the furnace more time.",0
        sim.combat.ready_weapon(TONGS,inv)
        w.update(heat=heat.heat(w,minute),last=minute,stage="carry",uid="")
        w.pop("fire_minutes",None)
        if stage=="fire" and w["material"]=="core:iron" and min(w["heat"])>=90:
            moodlets.impression(s,"hot_charge",minute)
        return GUIDE["carry"],1
    if action=="place" and stage=="carry" and piece==ANVIL:
        w.update(heat=heat.heat(w,minute),last=minute,stage="anvil",uid=uid)
        sim.combat.clear_ready_weapon()
        if "repair" in w:
            return "Repair the piece before it cools or lift it for another heat.",1
        return "Work on the anvil. Choose a pattern or resume hammering.",1
    if stage=="anvil" and piece==ANVIL:
        if action=="bank" and not w["rid"]:
            if reason:=pack_load.refusal(sim,{w["item"]:w["count"]}):
                return reason,0
            _return_stock(sim,inv,w)
            s.smith_work={}
            return "Cooled and stowed the unused ingot.",5
        if action=="pattern" and not w["rid"]:
            p=smith_patterns.patterns(sim).get(cmd.item)
            if not p:
                return "Choose a valid pattern.",0
            if reason:=requirements(sim,w,p):
                return reason,0
            req=costs(w,p)
            if not inv.consume(req):
                return "Missing fittings.",0
            meal_quality.move(s,req,"player")
            retire_consumed_artifacts(s,sim.registry,req,minute=minute,reason="Used at the anvil")
            batches=sim.metallurgy.consume_inputs(req)
            if batches:
                for k in ("quality","purity"):
                    w[k]=(w[k]+sum(getattr(b,k) for b in batches))//(1+len(batches))
            w.update(rid=p.rid,count=p.units)
            if p.fittings:
                w["fittings"] = p.fittings
            return "Pattern set. Strike glowing sections before they cool.",1
        if action=="strike" and w["rid"]:
            if cmd.item not in (HAMMER,ARMOR_HAMMER) or inv.count(cmd.item)<1:
                return "Bring a smithing hammer.",0
            if len(args)!=2 or not 0<=args[0]<heat.SECTIONS or not 0<=args[1]<=3000:
                return "Invalid hammer stroke.",0
            p=smith_patterns.patterns(sim).get(w["rid"])
            if not p:
                return "Pattern unavailable.",0
            sim.combat.ready_weapon(cmd.item,inv)
            loss=heat.hit(w,minute,*args,cmd.item==ARMOR_HAMMER,p.tab=="Armor",skills.bonus(sim,p.skill))
            moodlets.impression(s,"crushed" if w["damage"]>=100 else "cold_blow" if loss else "true_blow",minute)
            if heat.formed(w):
                moodlets.impression(s,"ready_edge",minute)
            if w["damage"]>=100:
                s.smith_work={}
                return salvage_fracture(sim,inv,w),1
            return (f"Damage +{loss}. Lift with tongs and reheat." if loss else
                    "Profile formed. Carry to the trough." if heat.formed(w) else "Metal drawn."),1
    if piece==TROUGH and stage=="carry" and action in ("dip","finish"):
        row=heat.heat(w,minute)
        if action=="dip":
            if max(row)<heat.WORKABLE:
                return "Already cold. Take it to the furnace.",0
            w.update(heat=[0]*heat.SECTIONS,last=minute,dipped=bool(w["rid"]))
            return "Cooled in the trough. Reheat at the furnace.",1
        if not heat.formed(w):
            return "Shape every section before the final quench.",0
        if min(row)<heat.WORKABLE:
            moodlets.impression(s,"lost_temper",minute)
            return "Cold spots remain. Reheat before the final quench.",0
        p=smith_patterns.patterns(sim).get(w["rid"])
        if not p:
            return "Pattern unavailable.",0
        from . import arrows
        product=arrows.product(p.iid,w["material"].removeprefix("core:"))
        if reason:=pack_load.refusal(sim,{product:p.count}):
            return reason,0
        fit=sum(w["shape"])//heat.SECTIONS
        msg=smith_patterns.finish(sim,p,w["material"],w["purity"],w["quality"],
                                  min(100,fit+2*int(w["dipped"])),w["damage"],w.get("fittings"))
        s.smith_work={}
        sim.crafting.sync_discoveries(inv)
        precise=fit>=90 and w["quality"]>=75 and not w["damage"]
        moodlets.impression(s,"master_smith" if precise else "quenched",minute)
        return msg,3
    return GUIDE.get(stage,"Start with ore at a smelter or an ingot at a furnace."),0
