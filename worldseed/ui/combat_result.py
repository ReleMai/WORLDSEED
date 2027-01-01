"""Keep an exact fallen target in the encounter panel without keeping combat active."""
from worldseed.config import MINUTES_PER_ACTION
from worldseed.entities.components import Inventory, Vitals
from worldseed.presentation import duel_scene
from worldseed.sim.commands import ProcessCarcassCommand, TacticalCommand, WaitCommand
from worldseed.systems import aftermath, encounter, fighting, remains, trauma
from worldseed.systems.state import CarcassState, CreatureState, NPCState
from .field_style import CREAM, GOLD, RULE, tile
from .forester_hud import MUTED
from .session import NavigationStack, RouteState
from .town_windows import label
from .widgets import select_menu
from .quick_equipment import PACK, handle_prompt

ATTACK = "__attack_fallen__"
SWITCH = "__next_enemy__"
RED = (253,154,114)


def name(sim,target):
    if isinstance(target,CarcassState):
        sp=sim.registry.species.get(target.species_id)
        return sp.name if sp and target.species_id in sim.known_species_ids() else "Creature"
    return encounter.label(sim,target)


def status(sim,target):
    if aftermath.bound(sim,target):
        return f"Hands tied · {sim.state.combat_recovery[target.uid]-sim.clock.minute} min until free"
    if aftermath.fallen(sim,target):
        return f"Unconscious · {sim.state.combat_recovery[target.uid]-sim.clock.minute} min until waking"
    if isinstance(target,CarcassState):
        sp=sim.registry.species.get(target.species_id)
        if sp and "night" in sp.habitats:
            return "Dead · " + ("Salvaged" if target.butchered else "Salvageable remains")
        quality=sim.processing.quality_at(target,sim.clock.minute)
        return "Dead · " + ("Spoiled" if quality<=10 else f"Carcass quality {quality}%")
    return "Dead · Personal belongings"


def actions(sim,target):
    """Used for the encounter buttons and verb rows on the exact right-clicked target."""
    person=isinstance(target,NPCState)
    if aftermath.fallen(sim,target):
        if target.uid in sim.state.player_party:
            return [("wait","Wait to talk")]
        rows=[("loot","Loot"),("finish","Finish off"),("wait","Wait to talk" if person else "Wait for it to wake")]
        if not sim.interiors.player_presence():
            rows.insert(2,("again","Attack again"))
        if person:
            if not aftermath.bound(sim,target) and sim.entities.get(sim.player_id, Inventory).count("core:crude_hand_ties"):
                rows.append(("restrain","Tie hands · +30 min"))
            from worldseed.systems.bounty_board import accepted
            if accepted(sim,target):
                rows.insert(0,("capture","Bind and escort to prison"))
            from worldseed.systems.language import barrier
            if not barrier(sim.state,target):
                rows.append(("press","Press for information"))
            rows.append(("release","Help up and release"))
        return rows
    if person:
        return [("loot","Loot body")]
    rows=[]
    sp=sim.registry.species.get(target.species_id)
    if target.embedded_items:
        rows.append(("recover","Loot embedded projectiles"))
    if sp and "night" in sp.habitats:
        if not target.butchered and sp.drops:
            rows.append(("salvage","Loot remains"))
        return rows
    if sp and sim.processing.quality_at(target,sim.clock.minute)>10:
        if not target.skinned:
            rows.append(("skin","Pluck" if "core:drake_feathers" in sp.carcass else "Skin carcass"))
        if not target.butchered:
            if any(p.get("name") not in target.harvested_parts for p in sp.harvest_parts):
                rows.append(("anatomy","Harvest parts"))
            rows.append(("butcher","Butcher"))
        else:
            rows.append(("debone","Debone and finish"))
    if not sim.state.carried_carcass:
        rows.append(("carry","Carry carcass"))
    return rows


def context(sim,targets):
    result={}
    for target in targets:
        down=aftermath.fallen(sim,target)
        title=name(sim,target)
        for action,verb in [("open","Unconscious" if down else "Examine body"),*actions(sim,target)]:
            result[f"body:{target.uid}:{action}"]=(f"{verb} · {title}",target,action)
    return result


def draw(t,title,rows,selected,start,total,data):
    pg=t.pg
    heading='Field dressing' if data.get('equipment') else title
    x,y,w,h,*_=t._floating_feature_shell('encounter','Combat',heading,show_heading=False)
    t._panel_reset_input_regions()
    l,top,width=x+30,y+56,w-60
    left=pg.Rect(l,top,width//2-25,y+h-top-123)
    right=left.move(width//2+25,0)
    label(t,data["name"],pg.Rect(l+12,top+8,left.w-24,30),CREAM,size=20,display=True,center=True)
    label(t,data["status"],pg.Rect(l+8,top+41,left.w-16,24),GOLD,size=16,bold=True,center=True)
    scene=pg.Rect(l+4,top+74,left.w-8,max(1,left.h-125))
    data["scene"]=scene
    duel_scene.paint(t,scene,data["actors"],down=True,dead=data["status"].startswith("Dead"))
    label(t,data["detail"],pg.Rect(l+8,left.bottom-43,left.w-16,34),CREAM,center=True)
    label(t,data["header"],pg.Rect(right.x,top,right.w,26),GOLD,size=17,bold=True,display=True)
    from . import gear_compare
    hover=None
    step=min(56,max(1,(right.h-35)//max(1,len(rows))))
    for i,row in enumerate(rows):
        rect=pg.Rect(right.x,top+32+i*step,right.w,max(1,step-3))
        tile(t,rect,i==selected,hover=rect.collidepoint(t._last_mouse),raised=True)
        main,_,hint=row.label.partition(' · ')
        lot=data.get("lots",{}).get(row.key)
        target=data.get("target")
        card=gear_compare.loot(data["sim"],target.uid,lot.item,lot.count,
                               "" if target.alive else "body") if lot and not lot.purse else None
        if card:
            ink=gear_compare.RARITY.get(card["rarity"],CREAM)
            icon=pg.Rect(rect.x+7,rect.y+2,rect.h-4,rect.h-4)
            t._panel_item_icon(lot.item,icon,card["finish"])
            prefix=row.label[:5] if row.label.startswith("[") else ""
            text=prefix+str(lot.count)+" × "+card["title"]
            box=pg.Rect(icon.right+6,rect.y,rect.right-icon.right-16,rect.h)
            label(t,text,box.move(0,-9 if rect.h>=41 else 0),ink,bold=True)
            if rect.h>=41:
                label(t,card["rarity"]+"  ·  "+card["material"],box.move(0,11),MUTED,size=14)
            if rect.collidepoint(t._last_mouse):hover=(card,rect)
        elif rect.h>=41 and hint:
            label(t,main,rect.inflate(-26,0).move(0,-10),GOLD if i==selected else CREAM,bold=True)
            label(t,hint,rect.inflate(-26,0).move(0,10),MUTED,size=14)
        else:
            label(t,row.label,rect.inflate(-26,0),GOLD if i==selected else CREAM,bold=i==selected)
        t._ui_target(rect,f"UI_SELECT:{i}")
    bottom=y+h-56
    pg.draw.line(t.screen,RULE,(l,bottom-48),(l+width,bottom-48))
    label(t,data["note"],pg.Rect(l,bottom-43,width,31),RED if data["warning"] else CREAM,size=15,center=True)
    t._button(pg.Rect(l,bottom,112,28),"Back" if data["child"] else "Leave","ESC")
    if data.get("equipment"):
        t._button(pg.Rect(l+122,bottom,120,28),"Pack  [I]",PACK,prominent=True)
        if data.get("sim") and total<=len(rows):
            from worldseed.systems.gear_slots import in_hand
            sim=data['sim']
            item=sim.registry.items.get(in_hand(sim.state))
            if item:
                t._draw_item_icon(item.id,pg.Rect(l+261,bottom-7,42,42))
            label(t,'In hand   ·   '+(item.name if item else 'Bare hands'),
                  pg.Rect(l+311,bottom,width-317,28),GOLD)
    if total>len(rows):
        t._button((l+width-205,bottom,96,28),"Previous","PGUP",enabled=start>0)
        t._button((l+width-102,bottom,102,28),"Next","PGDN",enabled=start+len(rows)<total)
    elif not data.get('equipment') or not data.get('sim'):
        label(t,"Select an action or press Enter",pg.Rect(l+248,bottom,width-252,28),GOLD,size=14,center=True)
    if hover:gear_compare.draw(t,*hover)
    pg.display.flip()
    t.clock.tick(120)


def _scene(sim,target):
    if isinstance(target,CarcassState):
        target=CreatureState(target.source_uid,target.species_id,target.x,target.y,target.z,0)
    return duel_scene.cast(sim,target,sim.state.player_readied_weapon)


def _wait(ctx,t,target,scene=None):
    from worldseed.app import _talk_action
    sim=ctx.sim
    vit=sim.entities.get(sim.player_id,Vitals)
    if sim.combat_active():
        return "Deal with nearby attackers before waiting."
    # One bounded wait, never a time skip across an active encounter.
    remaining=sim.state.combat_recovery[target.uid]-sim.clock.minute
    before=vit.hp
    for _ in range((min(60,remaining)+MINUTES_PER_ACTION-1)//MINUTES_PER_ACTION):
        sim.execute(WaitCommand(sim.player_id,MINUTES_PER_ACTION))
        if vit.hp<before or sim.combat_active() or not remains.reachable(sim,target):
            break
        if not aftermath.fallen(sim,target):
            break
    if vit.hp<before or sim.combat_active():
        return "Danger interrupted your wait."
    if not remains.reachable(sim,target):
        return "They are no longer within reach."
    if aftermath.fallen(sim,target):
        return "Still unconscious."
    if isinstance(target,NPCState) and target.alive:
        if scene:
            duel_scene.recovery(t, scene.get('scene'), scene['actors'])
        return _talk_action(ctx,t,target.uid)
    return "The creature wakes." if getattr(target,"hp",0)>0 else "They died of their injuries."


def review(ctx,t,target,nav=None,*,initial="open",note=""):
    """Resolve one or more actions, refreshing from authoritative state after each."""
    sim=ctx.sim
    nav=nav or NavigationStack(RouteState("encounter","Combat"))
    depth=nav.depth
    nav.push(RouteState("body","After the fight"))
    live=getattr(t,"_live_panels",None)
    vit=sim.entities.get(sim.player_id,Vitals)
    try:
        while (nav.depth>depth and vit.hp>0 and not trauma.blackout(sim.state.player_wounds,sim.clock.minute)
               and remains.resolve(sim,target.uid) is target):
            route=nav.current
            nearby=remains.reachable(sim,target)
            sleeping=aftermath.fallen(sim,target)
            child=nav.depth>depth+1
            lots={}
            prompt=note
            if route.route_id=="finish":
                rows=[("back","Stay your hand"),("confirm","Finish off")]
                prompt="This will kill them. Witnesses can report you." if isinstance(target,NPCState) else "This will kill the creature."
            elif route.route_id=="loot" and not nearby:
                nav.back()
                note="Move next to the body first."
                continue
            elif route.route_id=="loot":
                lots={lot.token:lot for lot in aftermath.belongings(sim,target)}
                rows=[(token,lot.describe(sim)) for token,lot in lots.items()]
                if sleeping:
                    if lots:rows.insert(0,("all","Take all"))
                    prompt="They may wake up while you search."
                elif lots:
                    chosen=route.payload.setdefault("chosen",set())
                    chosen.intersection_update(lots)
                    rows=[("all","Take all")] + ([("selected",f"Take selected · {len(chosen)}")] if chosen else []) + [
                        (k,("[x]  " if k in chosen else "[ ]  ")+lot.describe(sim)) for k,lot in lots.items()]
                    prompt="Select stacks, then take them together. Witnesses may report you."
                if not lots:
                    rows=[("back","Back")]
                    prompt="No belongings remain."
            elif not nearby:
                rows=[] if sim.interiors.player_presence() else [("approach","Step closer")]
                prompt="Move next to the body first."
            else:
                rows=actions(sim,target)
                if sim.combat_active():
                    rows.insert(0,("switch","Face the next attacker"))
                if not rows:
                    prompt=note or "Nothing else can be recovered."
            if not rows:
                rows=[("back","Leave")]
            data = {}
            if initial!="open":
                key,initial=initial,"open"
                if key not in dict(rows):
                    return "That action is no longer available."
            else:
                native=hasattr(t,"_floating_feature_shell")
                detail="Within reach" if nearby else "Out of reach"
                if not sim.interiors.player_presence():
                    gap=fighting.distance(sim,target)
                    detail+=f"   ·   {gap} tile"+("s" if gap!=1 else "")
                if sleeping:
                    detail+=f"   ·   {target.hp} HP"
                data=dict(name=name(sim,target),status=status(sim,target),detail=detail,child=child,sim=sim,
                          target=target,lots=lots,
                          actors=_scene(sim,target) if native else None,header=route.title,
                          equipment=not child and isinstance(target,CarcassState),
                          warning=route.route_id=="finish",note=prompt or "Time is paused until you act.")
                key=select_menu(t,name(sim,target)+" · "+("Unconscious" if sleeping else "Dead"),rows,
                                state=route,subtitle=prompt,presentation="combat_result" if native else "",
                                presentation_data=data,equipment=data["equipment"])
                if data["equipment"]:
                    result=handle_prompt(ctx,t,nav,key)
                    if result is not None:
                        note=result
                        continue
            if not key or key=="back":
                nav.back()
                continue
            if key not in dict(rows):
                continue
            if remains.resolve(sim,target.uid) is not target:
                return "That target has changed."
            if key=="switch":
                return SWITCH
            if key=="again":
                return ATTACK
            if key=="finish":
                nav.push(RouteState("finish","End their life?"))
                continue
            if key=="loot" and isinstance(target,NPCState):
                if not aftermath.belongings(sim,target):
                    note="No personal belongings are available."
                    continue
                nav.push(RouteState("loot","Belongings"))
                continue
            if key=="wait":
                note=_wait(ctx,t,target,data)
                if live:live.refresh()
                if not aftermath.fallen(sim,target):
                    return note
                continue
            if key=="approach":
                command=TacticalCommand(sim.player_id,target.uid,"approach_body")
            elif isinstance(target,CarcassState):
                command=ProcessCarcassCommand(sim.player_id,target.uid,key)
            else:
                token=""
                if key in lots and not sleeping:
                    chosen.symmetric_difference_update({key})
                    continue
                if key in ("all","selected") and lots:
                    token="|".join(k for k in lots if key=="all" or k in chosen)
                    key="plunder" if sleeping else "loot_body"
                elif key in lots:
                    token,key=key,"plunder" if sleeping else "loot_body"
                elif key=="confirm":
                    key="finish"
                    nav.back()
                elif key=="press":
                    kind,uid,_=aftermath.intelligence(sim,target)
                    token=kind+":"+uid
                elif key=="loot":
                    key="extract"
                command=TacticalCommand(sim.player_id,target.uid,key,exchange_id=token)
            old=sim.log[-1] if sim.log else None
            sim.execute(command)
            if key=="finish" and data.get("scene") and not aftermath.fallen(sim,target):
                duel_scene.animate(t,data["scene"],data["actors"],"finish",landed=True,down=True)
            elif (sleeping and data.get('scene') and isinstance(target, NPCState) and target.alive
                  and not aftermath.fallen(sim, target)):
                duel_scene.recovery(t, data['scene'], data['actors'])
            note=sim.log[-1].message if sim.log and sim.log[-1] is not old else "No change."
            if live:live.refresh()
            target=remains.after(sim,target)
            if target is None:
                break
        return note
    finally:
        while nav.depth>depth:
            nav.back()
