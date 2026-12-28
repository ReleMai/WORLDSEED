"""Live body chart, diet and equipped loadout. Buttons request existing action routes."""
from worldseed.entities.components import Vitals
from worldseed.systems import metabolism, trauma
from worldseed.ui.field_style import CREAM, GOLD, INK, RULE, face, tile
from worldseed.ui.town_windows import label

JADE=(130,203,178)
RUST=(243,142,109)
GROUPS=('protein','vegetable','grain','fruit','fats')
TABS=('Anatomy','Nutrition','Gear')


def part_report(state,part):
    wounds=[w for w in state.player_wounds if w.get('part')==part]
    group=trauma.armor_group(part)
    lines=[f"Condition   {state.player_body_parts.get(part,100)}/100",
           f"{group.title()} impairment   {trauma.impairment(state.player_wounds,group)}%",
           f"Wounds   {len(wounds)}"]
    if not wounds:
        lines.append('No recorded wounds here.')
    for i,w in enumerate(wounds,1):
        lines.extend(('',f"{i} · {w.get('type','Wound').title()} · {w.get('tissue','tissue')}",
                      f"Severity {w.get('severity',0)}  ·  Age {w.get('age_hours',0)} h",
                      f"Bleeding {w.get('bleeding',0)}  ·  Infection {w.get('infection',0)}",
                      f"Scar {w.get('scar',0)}%"))
        if w.get('organ_damage'):
            lines.append(f"{w.get('organ','Organ').title()} damage {w['organ_damage']}")
        if w.get('fracture'):
            lines.append('Splinted' if w.get('splinted') else 'Fracture · unbraced')
        lines.extend(k.title() for k in ('cleaned','bandaged') if w.get(k))
        lines.extend(f"{action} · {item.split(':')[-1]}" for item,action in trauma.treatments(w))
    return '\n'.join(lines)


def diet_history(sim):
    lines=[]
    for meal in reversed(sim.state.player_diet_history):
        age=max(0,sim.clock.minute-meal['minute'])
        lines += [f"{meal['name']}   ·   {age//60} h {age%60} min ago",f"{meal['calories']} kcal",
                  '   '.join(f"{key.title()} {meal.get(key,0)}g" for key in ('protein','carbs','fat','fiber')),
                  '   '.join(f'{key.title()} +{n}' for key,n in meal.get('groups',{}).items() if n>0),'']
    return '\n'.join(lines) or 'No servings recorded yet.'


def _bar(t,r,caption,value,limit=100,tone=JADE):
    label(t,caption,r.move(0,-4),size=14)
    score=face(t,14,bold=True).render(str(value),True,CREAM)
    t.screen.blit(score,score.get_rect(midright=(r.right,r.centery-4)))
    track=t.pg.Rect(r.x,r.bottom-6,r.w,4)
    t.pg.draw.rect(t.screen,RULE,track)
    track.w=int(track.w*max(0,min(1,value/limit)))
    t.pg.draw.rect(t.screen,tone,track)


def _portrait(t,r,state):
    from worldseed.presentation.character_models import player_look, model_surface
    pg=t.pg
    tile(t,r)
    # The same dressed rig as the local view, including the equipped layers.
    from dataclasses import replace
    from worldseed.presentation.actor_poses import Pose
    avatar=model_surface(pg,replace(player_look(state),pose=Pose()))
    avatar=avatar.subsurface(avatar.get_bounding_rect())
    scale=min(4,(r.h-28)/avatar.get_height(),(r.w-12)/avatar.get_width())
    avatar=pg.transform.scale_by(avatar,scale)
    pg.draw.ellipse(t.screen,INK,(r.centerx-r.w//3,r.centery+avatar.get_height()//2-7,r.w*2//3,11))
    t.screen.blit(avatar,avatar.get_rect(center=r.center))


def _anatomy(t,r,sim):
    pg=t.pg
    state=sim.state
    pw=r.w//4
    _portrait(t,pg.Rect(r.x,r.y,pw,r.h),state)
    width=(r.w-pw-24)//2
    pitch=r.h//6
    for i,part in enumerate(trauma.REGIONS):
        box=pg.Rect(r.x+pw+10+i%2*(width+8),r.y+i//2*pitch,width,pitch-4)
        wounds=sum(w.get('part')==part for w in state.player_wounds)
        caption=part.replace('_',' ').title()
        if wounds:caption+=f'  ·  {wounds} wound'+('s' if wounds>1 else '')
        tile(t,box,hover=box.collidepoint(t._last_mouse),raised=True)
        hp=state.player_body_parts.get(part,100)
        _bar(t,box.inflate(-18,-6),caption,hp,tone=RUST if wounds or hp<60 else JADE)
        t._ui_target(box,'UI_ACTION:part:'+part)


def _nutrition(t,r,sim):
    pg=t.pg
    state=sim.state
    m=state.player_metabolism
    totals=sim.nutrition.seven_day_totals(sim.clock.minute)
    width=(r.w-12)//2
    left,right=pg.Rect(r.x,r.y,width,r.h),pg.Rect(r.x+width+12,r.y,width,r.h)
    for box in (left,right):tile(t,box)
    pitch=(r.h-20)//10
    def row(side,i):
        return pg.Rect(side.x+14,side.y+8+i*pitch,width-28,pitch)
    label(t,'Food balance',row(left,0),GOLD,size=16,display=True)
    for i,group in enumerate(GROUPS,1):
        _bar(t,row(left,i),group.title(),state.player_nutrition.get(group,0),tone=GOLD)
    label(t,'Reserves',row(left,6),GOLD,size=16,display=True)
    for i,group in enumerate(('vitamins','minerals','electrolytes'),7):
        _bar(t,row(left,i),group.title(),m[group])
    label(t,'Digestion',row(right,0),GOLD,size=16,display=True)
    _bar(t,row(right,1),f"Stomach · ml / {metabolism.STOMACH_ML}",m['stomach_ml'],metabolism.STOMACH_ML)
    values=[f"{m['energy']} kcal stored · {m['digest_calories']} digesting",
            f"Last hour · {m['last_burn']} kcal spent",
            f"Lean {m['lean_g']/1000:g} kg · Fat {m['fat_g']/1000:g} kg",
            f"Protein {m['protein']}g · Carbs {m['carbs']}g · Fat {m['fat']}g"]
    for i,text in enumerate(values,2):label(t,text,row(right,i),size=14)
    label(t,'Last seven days',row(right,6),GOLD,size=16,display=True)
    label(t,f"{totals['meals']} servings · {totals['calories']:,} kcal",row(right,7))
    for i,(one,two) in enumerate((('protein','carbs'),('fat','fiber')),8):
        label(t,f"{one.title()} {totals[one]} g    ·    {two.title()} {totals[two]} g",row(right,i),size=14)


def _gear(t,r,sim):
    pg=t.pg
    state=sim.state
    pw=r.w//3
    _portrait(t,pg.Rect(r.x,r.y,pw,r.h),state)
    slots=['head','body','hands','legs','offhand']
    slots+=sorted(set(state.player_equipment)-set(slots))
    pairs=[('Readied',state.player_readied_weapon)]+[(k,state.player_equipment.get(k)) for k in slots]
    pitch=r.h//((len(pairs)+1)//2)
    width=(r.w-pw-24)//2
    for i,(slot,iid) in enumerate(pairs):
        box=pg.Rect(r.x+pw+10+i%2*(width+8),r.y+i//2*pitch,width,pitch-5)
        tile(t,box,raised=bool(iid))
        item=sim.registry.items.get(iid)
        text=box.inflate(-14,-4)
        if item:
            size=min(box.h-4,46)
            t._draw_item_icon(iid,pg.Rect(box.x+3,box.centery-size//2,size,size))
            text.x+=size
            text.w-=size
        label(t,slot.replace('_',' ').title(),pg.Rect(text.x,text.y,text.w,text.h//3),GOLD,size=14)
        label(t,item.name if item else 'Empty',pg.Rect(text.x,text.y+text.h//3,text.w,text.h//3),CREAM if item else (154,179,172),bold=bool(item))
        if item:
            art=state.artifacts.get(state.player_equipped_artifacts.get(slot,''))
            desc=f'Damage {item.weapon_damage}' if slot=='Readied' else f'Armor {item.armor}'
            if art:desc+=f' · {art.condition}%'
            label(t,desc,pg.Rect(text.x,text.y+text.h*2//3,text.w,text.h//3),JADE,size=13)


def show(t,sim,tab,note=''):
    pg=t.pg
    t._current_presentation='character_sheet'
    x,y,w,h,cx,cy,cw=t._floating_feature_shell('character','Character',sim.state.player_name,show_heading=False)
    for i,name in enumerate(TABS):
        t._button((cx+i*cw//3,cy,cw//3-4,31),name,'UI_ACTION:sheet:'+name,prominent=name==tab)
    vit=sim.entities.get(sim.player_id,Vitals)
    metrics=[f'Health   {vit.hp}/{vit.max_hp}',f'Blood   {vit.blood}%',f'Pain   {vit.pain}%',
             f'Shock   {trauma.shock(vit,sim.state.player_wounds)}%']
    if tab=='Nutrition':
        metrics=[f'Food   {100-vit.hunger}%',f'Water   {100-vit.thirst}%',f'Stamina   {vit.stamina}%',
                 f"Mass   {(sim.state.player_metabolism['lean_g']+sim.state.player_metabolism['fat_g'])/1000:.1f} kg"]
    for i,m in enumerate(metrics):
        label(t,m,pg.Rect(cx+i*cw//4,cy+37,cw//4,28),JADE,bold=True,center=True)
    area=pg.Rect(cx,cy+71,cw,y+h-cy-162)
    if tab=='Gear':
        _gear(t,area,sim)
        actions=[('equip','Equip'),('unequip','Remove'),('ready','Ready weapon'),('lower','Lower weapon'),('overview','Full record')]
        hint='Equip clothing or armor and manage your weapon.'
    elif tab=='Nutrition':
        _nutrition(t,area,sim)
        actions=[('history','Meal history'),('diet','Diet, recovery & illness')]
        hint='Food balance and reserves are scored out of 100.'
    else:
        _anatomy(t,area,sim)
        actions=[('treat','Treat wounds'),('medicine','Take tonic'),('diet','Illness & recovery'),('overview','Full record')]
        hint='Select a body part to review injuries, scars and treatments.'
    label(t,note or hint,pg.Rect(cx,y+h-83,cw,25),GOLD if note else CREAM,center=True)
    for i,(key,name) in enumerate(actions):
        width=cw//len(actions)
        t._button((cx+i*width,y+h-49,width-5,32),name,'UI_ACTION:care:'+key)
    pg.display.flip()
    t.clock.tick(120)
    key=t.read_key()
    if key in ('ESC','q'):return None
    if key in ('LEFT','RIGHT','\t'):
        return 'sheet:'+TABS[(TABS.index(tab)+(-1 if key=='LEFT' else 1))%len(TABS)]
    return key.removeprefix('UI_ACTION:') if key.startswith('UI_ACTION:') else ''
