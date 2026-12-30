"""Live body chart, diet and equipped loadout. Buttons request existing action routes."""
from worldseed.entities.components import Vitals
from worldseed.systems import metabolism, trauma
from worldseed.ui.field_style import CREAM, GOLD, INK, RULE, face, tile
from worldseed.ui.town_windows import label

JADE=(130,203,178)
RUST=(243,142,109)
GROUPS=('protein','vegetable','grain','fruit','fats')
TABS=('External','Internal','Nutrition')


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
    from dataclasses import replace
    from worldseed.presentation.actor_poses import Pose
    from worldseed.presentation.character_models import model_surface, player_look
    from .leatherwork import pocket
    pocket(t,r,well=True)
    t.pg.draw.circle(t.screen,(44,62,47),r.center,max(1,min(r.size)//2-8))
    t.pg.draw.circle(t.screen,(97,92,56),r.center,max(1,min(r.size)//2-8),1)
    # Use the same joint-space fittings as the map, with a fixed inspection pose.
    look=replace(player_look(state),pose=Pose())
    wounds=tuple(tuple(sorted(row.items())) for row in state.player_wounds)
    key=(r.size,look,wounds)
    if getattr(t,'_fitted_key',None)!=key:
        avatar=model_surface(t.pg,look)
        bounds=avatar.get_bounding_rect()
        scale=max(.01,min((r.w-18)/bounds.w,(r.h-28)/bounds.h))
        size=(max(1,round(bounds.w*scale)),max(1,round(bounds.h*scale)))
        t._fitted_image=t.pg.transform.scale(avatar.subsurface(bounds),size)
        t._fitted_key=key
    plate=t._fitted_image.get_rect(center=r.center)
    t.pg.draw.ellipse(t.screen,(34,22,16),(plate.x,plate.bottom-5,plate.w,9))
    t.screen.blit(t._fitted_image,plate)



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


def _show(t,sim,tab,slot,part,index,note,from_pack):
    from .gear_browser import draw_slots, draw_fittings
    from .health_chart import draw_health, detail, health_status
    pg=t.pg
    state=sim.state
    gear=tab=='Gear'
    t._current_presentation='character_sheet'
    panel='inventory_unified' if from_pack else 'gear' if gear else 'character'
    domain='Equipment' if gear else 'Health'
    x,y,w,h,cx,cy,cw=t._floating_feature_shell(panel,domain,state.player_name,show_heading=False)
    t._panel_reset_input_regions()
    vit=sim.entities.get(sim.player_id,Vitals)
    footer=pg.Rect(cx,y+h-130,cw,110)
    cmds={}
    if gear:
        from .leatherwork import button
        if from_pack:
            button(t,(x+w-271,y+20,80,27),'Pack','UI_ACTION:back')
            button(t,(x+w-184,y+20,88,27),'Gear','UI_REDRAW',prominent=True)
        label(t,state.player_name,pg.Rect(cx,cy,cw//2,24),GOLD,bold=True)
        label(t,f'{len(state.player_equipment)} worn   ·   Health {vit.hp}/{vit.max_hp}',
              pg.Rect(cx+cw//2,cy,cw//2,24),JADE,center=True)
        area=pg.Rect(cx,cy+31,cw,footer.y-cy-68)
        draw_slots(t,area,sim,slot,_portrait)
        cmds=draw_fittings(t,sim,footer,slot,index)
        hint='Select a slot to compare fittings.   ·   Left / Right cycles available items.'
    else:
        for i,name in enumerate(TABS):
            width=cw//3
            title={'External':'External  /  Skin','Internal':'Bones & organs'}.get(name,name)
            t._button((cx+i*width,cy,width-4,31),title,'UI_ACTION:sheet:'+name,prominent=tab==name)
        metrics=[f'Health   {vit.hp}/{vit.max_hp}',f'Blood   {vit.blood}%',f'Pain   {vit.pain}%',
                 f'Shock   {trauma.shock(vit,state.player_wounds)}%']
        if tab=='Nutrition':
            metrics=[f'Food   {100-vit.hunger}%',f'Water   {100-vit.thirst}%',f'Stamina   {vit.stamina}%',
                     f"Mass   {(state.player_metabolism['lean_g']+state.player_metabolism['fat_g'])/1000:.1f} kg"]
        for i,m in enumerate(metrics):
            label(t,m,pg.Rect(cx+i*cw//4,cy+34,cw//4,28),JADE,bold=True,center=True)
        area=pg.Rect(cx,cy+67,cw,footer.y-cy-101+(0 if part else 67))
        if tab=='Nutrition':
            _nutrition(t,area,sim)
            hint='Food balance and reserves are scored out of 100.'
            actions=(('history','Meal history'),('diet','Illness & recovery'),('medicine','Take tonic'))
        else:
            hover=draw_health(t,area,sim,tab=='Internal',part,index)
            hint=health_status(sim,hover) if hover else 'Hover over the chart for health.   ·   Select a body part for injuries and care.'
            if part:
                cmds=detail(t,sim,footer,part,index,tab=='Internal')
                actions=()
            else:
                actions=(('overview','Full record'),('diet','Illness & recovery'),('medicine','Take tonic'))
        for i,(key,name) in enumerate(actions):
            width=cw//len(actions)
            t._button((cx+i*width,y+h-53,width-5,32),name,'UI_ACTION:'+key)
    label(t,note or hint,pg.Rect(cx,area.bottom+2,cw,26),GOLD if note else CREAM,center=True)
    pg.display.flip()
    t.clock.tick(120)
    return t.read_key(),cmds


def character_panel(ctx,t,initial,nav=None):
    from .session import NavigationStack, RouteState
    from .health_chart import resolve_care
    from .screens import health_screen, equipment_screen
    from .widgets import view_text
    from .layout import screen_width
    from worldseed.entities.components import Inventory
    from worldseed.sim.commands import TreatDiseaseCommand
    from worldseed.systems.gear_slots import SLOTS
    sim=ctx.sim
    from_pack=nav is not None
    route=RouteState('fittings' if initial=='Gear' else 'health',initial)
    if from_pack:nav.push(route)
    else:nav=NavigationStack(route)
    tab='External' if initial=='Anatomy' else initial
    slot='head'
    note=''
    while True:
        current=nav.current
        key,commands=_show(t,sim,tab,slot,current.payload.get('part',''),current.selected,note,from_pack)
        if key=='UI_REDRAW':continue
        value=key.removeprefix('UI_ACTION:')
        note=''
        if value=='close_pack' and from_pack:
            nav.back()
            return 'close_pack'
        if value in ('ESC','q','back'):
            if current is not route:
                nav.back()
                continue
            if from_pack:nav.back()
            return None
        if value.startswith('sheet:') or value=='\t':
            if tab!='Gear':
                tab=value[6:] if value.startswith('sheet:') else TABS[(TABS.index(tab)+1)%len(TABS)]
                if current is not route and tab=='Nutrition':nav.back()
                current.selected=0
        elif value.startswith('slot:') and value[5:] in SLOTS:
            slot=value[5:]
            current.selected=0
        elif value.startswith('part:') and value[5:] in trauma.REGIONS:
            part=value[5:]
            if current is not route:nav.back()
            nav.push(RouteState('part',part,payload={'part':part}))
        elif value in ('prev','next','LEFT','RIGHT') or value.startswith('UI_WHEEL:'):
            current.selected+=-1 if value in ('prev','LEFT') or value.startswith('UI_WHEEL:-') else 1
        elif value in ('history','diet','overview'):
            width=screen_width(t.size()[0],100)
            inv=ctx.entities.get(ctx.player_id,Inventory)
            text=(diet_history(sim) if value=='history' else health_screen(sim,width) if value=='diet'
                  else equipment_screen(sim,ctx.registry,inv,width))
            child=nav.push(RouteState(value,{'history':'Meal history','diet':'Illness & recovery','overview':'Full record'}[value]))
            view_text(t,text,title=child.title,state=child)
            nav.back()
        elif value in commands or value=='medicine':
            if value=='medicine':
                if not any(uid in sim.state.infections and sim.state.infections[uid].stage=='symptomatic'
                           for uid in sim.state.player_infections):
                    note='No symptomatic infection.'
                    continue
                if not ctx.entities.get(ctx.player_id,Inventory).count('core:herbal_tonic'):
                    note='You need 1 herbal tonic.'
                    continue
                command=TreatDiseaseCommand(ctx.player_id)
            elif value.startswith('care:'):
                command=resolve_care(sim,*commands[value])
                if not command:continue
            else:command=commands[value]
            sim.execute(command)
            note=sim.log[-1].message if sim.log else ''
            current.selected=0
