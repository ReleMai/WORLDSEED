"""One free selection screen. Only committing a turn touches the world."""
from dataclasses import dataclass, replace

from worldseed.entities.components import Inventory, Vitals
from worldseed.presentation import duel_scene
from worldseed.sim.commands import DodgeCommand, MoveCommand, TacticalCommand, WaitCommand
from worldseed.systems import aftermath, arrows, assault_response, encounter, fighting, party, trauma
from .aftermath_menu import choose as choose_terms
from worldseed.systems.state import CreatureState
from .field_style import CREAM, GOLD, RULE, tile
from .router import classify_key
from .session import NavigationStack, RouteState
from .town_windows import label

JADE=(127,214,177)
ROSE=(246,150,118)


@dataclass
class Selection:
    uid:str=''
    weapon:str|None=None
    move:str=''
    part:str=''
    style:str='Normal'
    attack_fallen:bool=False
    ambush:bool=False

    def resolve(self,sim):
        actors=encounter.targets(sim,self.uid)
        if self.attack_fallen:
            down=sim.state.creatures.get(self.uid) or sim.state.npcs.get(self.uid)
            if aftermath.fallen(sim,down) and encounter.visible(sim,down,include_fallen=True):
                actors.insert(0,down)
            else:
                self.attack_fallen=False
        if not actors:return None
        target=actors[0]
        self.uid=target.uid
        ids=fighting.weapons(sim)
        indoor=sim.interiors.player_presence()
        if indoor:
            ids=[iid for iid in ids if not iid or any(not m.projectile for m in fighting.moves(sim,sim.registry.items[iid]))]
        if self.weapon not in ids:self.weapon=ids[0]
        weapon=arrows.loaded(sim.state, sim.registry.items.get(self.weapon))
        moves=fighting.moves(sim,weapon)
        if indoor:
            moves=tuple(m for m in moves if not m.projectile)
        move=next((m for m in moves if m.name==self.move),moves[0])
        self.move=move.name
        parts=fighting.anatomy(sim,target)
        if self.part not in parts:self.part='torso' if 'torso' in parts else parts[0]
        q=fighting.forecast(sim,target,weapon,move,self.part,self.style)
        self.ambush=fighting.distance(sim,target)<=q.reach and encounter.can_ambush(sim,target)
        if self.ambush:
            q=encounter.opening(sim,q)
        if self.attack_fallen and not move.projectile:
            q=replace(q,hit=100,dodge=0)
        return target,actors,ids,weapon,moves,move,parts,q


def _tell(sim,target):
    if aftermath.fallen(sim,target):
        return "Unconscious · cannot dodge a close strike"
    if isinstance(target,CreatureState):
        attack,_=sim.combat.creature_move(target,sim.turn+1)
        return target.behavior.replace('_',' ').title()+'   /   '+str(attack['name']).replace('_',' ').title()
    if aftermath.yielding(sim,target):
        return "I yield! Let me bargain." if fighting.distance(sim,target)<=1 else "I yield! Come closer for terms."
    if target.uid not in assault_response.opponents(sim.state):
        return '“Easy there. We can settle this with words.”'
    return 'Preparing   /   '+encounter.intent_name(sim,target)


def _show(t,sim,pick,data,note):
    from .quick_equipment import prompt_key
    pg=t.pg
    t._current_presentation='encounter'
    from worldseed.core.clock import civil_time
    time=civil_time(sim.clock.minute)
    x,y,w,h,l,top,width=t._floating_feature_shell('encounter','Combat',f'Your turn   /   {time}',show_heading=False)
    t._panel_reset_input_regions()
    bottom=y+h-16
    vit=sim.entities.get(sim.player_id,Vitals)
    def row(rx,ry,rw,rh,entries):
        for i,(key,title,selected) in enumerate(entries):
            a=rx+rw*i//len(entries)
            b=rx+rw*(i+1)//len(entries)
            t._button((a,ry,b-a-4,rh),title,'UI_ACTION:'+key,prominent=selected)
    def line(rx,ry,rw,text,ink=GOLD,*,bold=False,center=False,size=15):
        label(t,text,pg.Rect(rx,ry,rw,24),ink,size=size,bold=bold,center=center)
    box=actors=None
    buttons=[('wait','Wait  [.]',False)]
    if not sim.interiors.player_presence():
        buttons.insert(0,('dodge','Dodge',False))
    if data:
        target,others,ids,weapon,moves,move,parts,q=data
        animal=isinstance(target,CreatureState)
        gap=fighting.distance(sim,target)
        allies=party.members(sim,nearby=True)
        lw=width*51//100
        right=l+lw+16
        rw=width-lw-16
        mid=bottom-(138 if allies else 101)
        lhs=pg.Rect(l,top,lw,mid-top)
        tile(t,lhs)
        for i,(name,hp,limit,ink) in enumerate((
                (sim.state.player_name,vit.hp,vit.max_hp,JADE),
                (encounter.label(sim,target),target.hp,sim.registry.species[target.species_id].max_hp if animal else 100,ROSE))):
            start=l+12+i*(lw//2)
            span=lw//2-24
            line(start,top+6,span,f'{name}    {hp} HP',ink,bold=True)
            pg.draw.rect(t.screen,RULE,(start,top+35,span,5))
            pg.draw.rect(t.screen,ink,(start,top+35,min(span,span*max(0,hp)//max(1,limit)),5))
        box=pg.Rect(l+3,top+45,lw-6,max(1,mid-top-152))
        actors=duel_scene.cast(sim,target,pick.weapon)
        duel_scene.paint(t,box,actors,down=pick.attack_fallen)
        line(l+10,mid-104,lw-20,_tell(sim,target),CREAM,bold=True,center=True,size=16)
        distance='1 tile' if gap==1 else f'{gap} tiles'
        line(l+10,mid-78,lw-20,f'{distance} away   ·   Reach {q.reach}   ·   Stamina {vit.stamina}',JADE if gap<=q.reach else GOLD,center=True)
        if len(others)>1:
            row(l+12,mid-40,lw-20,30,[('next',f'Change opponent  /  {len(others)} in sight',False)])
        else:
            line(l+8,mid-43,lw-16,'WASD to step    ·    Esc to view the field',center=True,size=14)
        stages=(mid-top-67)//13
        def title(i,text):
            line(right,top+stages*i,rw,text,GOLD,bold=True,size=14)
        ammo = weapon.ammo_item if weapon and move.projectile else None
        if ammo:
            count = sim.entities.get(sim.player_id, Inventory).count(ammo)
            title(0, f'WEAPON   /   {sim.registry.items[ammo].name} ×{count}')
        else:
            title(0,'WEAPON')
        dest=top+stages
        for ox,key,name in ((right,'prev','‹'),(right+rw-36,'nextweapon','›')):
            t._button((ox,dest,36,stages-2),name,'UI_ACTION:'+key,enabled=len(ids)>1)
        icon = min(38,stages-4) if weapon and rw>270 else 0
        if icon:
            t._draw_item_icon(weapon.id,pg.Rect(right+40,dest+(stages-icon)//2,icon,icon))
        line(right+38+icon,dest+(stages-24)//2,rw-76-icon,
             weapon.name if weapon else 'Bare hands',CREAM,bold=True,center=True,size=17)
        title(2,'APPROACH')
        row(right,top+3*stages,rw,stages-2,[('style:'+k,k,k==pick.style) for k in fighting.STYLES])
        title(4,'TECHNIQUE    /    '+('Knockout' if move.stun else 'Lethal'))
        if len(moves)>3 or max(len(m.name) for m in moves)>16:
            # Long personal techniques need a full-width name.
            for ox,key,name in ((right,'prevhit','‹'),(right+rw-36,'nexthit','›')):
                t._button((ox,top+5*stages,36,stages-2),name,'UI_ACTION:'+key)
            line(right+38,top+5*stages+(stages-24)//2,rw-76,move.name,CREAM,bold=True,center=True)
        else:
            row(right,top+5*stages,rw,stages-2,[('move:'+m.name,m.name,m==move) for m in moves])
        title(6,'TARGET AREA')
        cols=max(2,(len(parts)+3)//4)
        count=(len(parts)+cols-1)//cols
        cell=min(stages+7,4*stages//count)
        for i in range(count):
            row(right,top+7*stages+i*cell,rw,cell-3,
                [('part:'+part,part.replace('_',' ').title(),part==pick.part) for part in parts[i*cols:(i+1)*cols]])
        line(right,mid-73,rw,f'{q.hit}% hit    ·    ~{q.damage} damage    ·    {q.dodge}% dodge',JADE,bold=True)
        line(right,mid-49,rw,f'Armor {q.armor}    ·    Costs {q.stamina} stamina    ·    {q.delay/100:.2f} beats',CREAM)
        line(right,mid-25,rw,'Unseen · first strike bonus included' if pick.ambush else 'Two chances to respond' if q.ticks>1 else 'One chance to respond',GOLD)
        primary=('strike',move.name if len(move.name)<13 else 'Strike',True) if gap<=q.reach else ('advance','Advance',True)
        if pick.ambush:
            primary=('sneak','Sneak attack',True)
        buttons[:0]=[primary] if sim.interiors.player_presence() else [primary,('withdraw','Withdraw',False)]
        if pick.attack_fallen:
            buttons=[('strike','Strike',True),('result','Back to options',False)]
        elif not animal and aftermath.yielding(sim,target):
            if gap<=1:
                buttons[0]=('terms','Hear offer',True)
                buttons.insert(1,('strike','Strike',False))
            elif primary[0]=='strike':
                buttons.insert(0,('advance','Approach',True))
        elif not animal:
            hostile=target.uid in assault_response.opponents(sim.state)
            title=f'Parley  {encounter.parley_chance(sim,target)}%' if hostile else 'Talk'
            if hostile:
                if encounter.upper_hand(sim,target):
                    title = 'Parley · Talk'
                buttons.append(('surrender','Surrender',False))
            buttons.append(('parley',title,False))
        if allies and not pick.attack_fallen:
            order=sim.state.party_order
            row(l,mid+5,width,31,[('focus',f'Focus attack  ·  {len(allies)}',order=='focus'),
                                 ('retreat','Order retreat',order=='retreat'),('follow','Regroup',order=='follow')])
    else:
        line(l,top+48,width,'Threat out of sight',bold=True,center=True,size=19)
        line(l,top+91,width,'Step with WASD, dodge or wait for contact. Esc returns to the field.',CREAM,center=True)
    out=trauma.blackout(sim.state.player_wounds,sim.clock.minute)
    if not out:
        buttons.append(('open_inventory','Pack [I]',False))
    if out:
        buttons=[('wait','Wait  [.]',True)]
        note=f'Unconscious   ·   Wait {out} more min to regain control.'
    pg.draw.line(t.screen,RULE,(l,bottom-90),(l+width,bottom-90))
    line(l,bottom-83,width,note or 'Choose an action. Each turn advances the world by one minute.',CREAM,center=True)
    row(l,bottom-46,width,43,buttons)
    pg.display.flip()
    t.clock.tick(120)
    return (t.read_key() if out else prompt_key(t)),box,actors


def _resolve(sim,pick,data,key):
    intent=classify_key(key)
    if intent.kind=='actions' and (not data or trauma.blackout(sim.state.player_wounds,sim.clock.minute)):
        return WaitCommand(sim.player_id,1)
    if intent.kind=='move':return MoveCommand(sim.player_id,*intent.value)
    if key in ('wait','.'):return WaitCommand(sim.player_id,1)
    if key=='dodge':return DodgeCommand(sim.player_id)
    if not data:return
    target,others,ids,weapon,moves,move,parts,q=data
    if key=='next':
        pick.attack_fallen=False
        choices=sorted(a.uid for a in others)
        pick.uid=choices[(choices.index(target.uid)+1)%len(choices)]
    if key in ('prev','nextweapon'):
        pick.weapon=ids[(ids.index(pick.weapon)+(1 if key=='nextweapon' else -1))%len(ids)]
        pick.move=''
    if key in ('prevhit','nexthit'):
        pick.move=moves[(moves.index(move)+(1 if key=='nexthit' else -1))%len(moves)].name
    if key.startswith('part:'):pick.part=key[5:]
    if key.startswith('move:'):pick.move=key[5:]
    if key.startswith('style:') and key[6:] in fighting.STYLES:pick.style=key[6:]
    if intent.kind=='actions':key='advance' if fighting.distance(sim,target)>q.reach else 'strike'
    if pick.ambush and key=='strike':key='sneak'
    if key in ('strike','sneak','advance','withdraw','parley','surrender','focus','retreat','follow'):
        if pick.attack_fallen and key=='strike':
            key='strike_fallen'
        return TacticalCommand(sim.player_id,pick.uid,key,pick.weapon,pick.part,pick.move,pick.style)


def panel(ctx,t,uid='',*,initial='open'):
    from worldseed.systems import remains
    from . import combat_result
    sim=ctx.sim
    nav=NavigationStack(RouteState('encounter','Combat'))
    route=nav.current
    pick=Selection(uid)
    route.payload['choices']=pick
    vit=sim.entities.get(sim.player_id,Vitals)
    note=''
    live=t._live_panels
    with live.clock.pause_realtime():
        live.refresh()
        while vit.hp>0:
            body=remains.resolve(sim,pick.uid) if pick.uid and not pick.attack_fallen else None
            if body is not None and not trauma.blackout(sim.state.player_wounds,sim.clock.minute):
                outcome=combat_result.review(ctx,t,body,nav,initial=initial,note=note)
                initial='open'
                if outcome==combat_result.ATTACK:
                    pick.attack_fallen=True
                elif outcome==combat_result.SWITCH:
                    pick.uid=''
                else:
                    return outcome
                note=''
                continue
            data=pick.resolve(sim)
            if not data and not sim.combat_active():return note or 'No opponent in sight.'
            token,box,actors=_show(t,sim,pick,data,note)
            from .quick_equipment import handle_prompt
            result=handle_prompt(ctx,t,nav,token)
            if result is not None:
                note=result
                pick.weapon=None
                continue
            key=token.removeprefix('UI_ACTION:')
            if pick.attack_fallen and key in ('ESC','q','back','result'):
                pick.attack_fallen=False
                continue
            if key in ('ESC','q','back'):return note or ('Enter to resume tactics.' if sim.combat_active() else '')
            if (key=='parley' and data and not isinstance(data[0],CreatureState)
                    and pick.uid not in assault_response.opponents(sim.state)):
                # A peaceful introduction is not an attempt to end combat.
                from worldseed import app
                from .auto_pickup import walk_to_visible_target
                if sim.combat_active():
                    note='Break contact with your opponent before talking.'
                    continue
                if sim.npcs.speaker_uid==pick.uid:
                    return app.UI_BACK
                if sim.interiors.player_presence():
                    return app._talk_action(ctx,t,pick.uid)
                return app._approach_person(ctx,t,data[0],walk_to_visible_target,nav)
            if (data and aftermath.yielding(sim,data[0]) and
                    (key=='terms' or classify_key(key).kind=='actions')):
                if fighting.distance(sim,data[0])>1:
                    command=TacticalCommand(sim.player_id,pick.uid,'advance')
                else:
                    command=choose_terms(t,sim,data[0],nav)
            else:
                command=_resolve(sim,pick,data,key)
            if command is None:continue
            before=sim.turn
            previous=sim.log[-1] if sim.log else None
            old=sim._visual_effect_counter
            if data:
                target=data[0]
                counter='pounce' if isinstance(target,CreatureState) else encounter.npc_move(sim,target)[1].motion
            talks = (key=='parley' and data and not isinstance(target,CreatureState)
                     and encounter.upper_hand(sim,target))
            if getattr(t,'_local_sound',None) and getattr(command,'verb','') in ('strike','sneak','strike_fallen'):
                t._local_sound.play('cut',.42)
            result=sim.execute(command)
            note=sim.log[-1].message if sim.log else ''
            if before==sim.turn:continue
            verb=getattr(command,'verb','')
            if data:
                effects=[fx for fx in sim.visual_effects if fx['uid']>old]
                if verb in ('strike','sneak','strike_fallen'):
                    landed=bool(effects and effects[0].get('hit'))
                    dead = target.hp <= 0 or not getattr(target, 'alive', True)
                    down = (not encounter.standing(sim, target) if isinstance(target, CreatureState)
                            else dead or aftermath.fallen(sim, target))
                    duel_scene.animate(t,box,actors,data[5].motion,False,landed,down,dead)
                    for entry in reversed(sim.log):
                        if entry is previous:break
                        if entry.message.startswith(command.move+' · ') and entry.message!=note:
                            note=entry.message+'    /    '+note
                            break
                elif isinstance(command,DodgeCommand) and result.instant_action:
                    # The encounter has its own replay. Do not replay it again on exit.
                    t._instant_gesture=None
                    duel_scene.animate(t,box,actors,'evade')
                elif verb in ('advance','withdraw') or isinstance(command,MoveCommand):
                    duel_scene.animate(t,box,actors,'step')
                showing_helper=False
                for fx in effects:
                    if fx.get('attacker')==target.uid:
                        duel_scene.animate(t,box,actors,counter,True,fx['hit'])
                    elif fx.get('attacker') and not showing_helper and actors:
                        # Keep the replay short even when several guards act.
                        helper=sim.state.npcs.get(fx['attacker'])
                        if encounter.visible(sim,helper):
                            showing_helper=True
                            look=duel_scene.npc_look(sim,helper,helper.uid)
                            duel_scene.animate(t,box,(actors[0],look,False,actors[3]),
                                               fx.get('motion','swing'),True,fx['hit'])
                    if fx.get('ally') and fx.get('opponent')==target.uid:
                        ally=sim.state.npcs.get(fx['ally'])
                        if encounter.visible(sim,ally):
                            look=duel_scene.npc_look(sim,ally,ally.uid)
                            duel_scene.animate(t,box,(look,*actors[1:]),fx['motion'],False,fx['hit'])
                if actors:
                    out = bool(trauma.blackout(sim.state.player_wounds, sim.clock.minute))
                    if out != (actors[0].pose.action == 'downed'):
                        duel_scene.recovery(t, box, actors, 'collapse' if out else 'rise', player=True)
                    elif (not out and not actors[2] and actors[1].pose.action != 'beg'
                          and aftermath.yielding(sim, target) and encounter.visible(sim, target)):
                        duel_scene.recovery(t, box, actors, 'beg')
            live.refresh()
            if data and (body:=remains.after(sim,target)) is not None:
                pick.uid=body.uid
                pick.attack_fallen=False
                continue
            if sim.interiors.player_presence() and verb in ("strike","sneak"):continue
            if talks and not sim.combat_active():
                from worldseed import app
                return app._talk_action(ctx,t,target.uid)
            if not sim.combat_active() and verb!='advance':return note
    return note
