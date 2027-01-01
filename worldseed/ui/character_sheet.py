"""Live body chart, diet and equipped loadout. Buttons request existing action routes."""
from worldseed.entities.components import Vitals
from worldseed.systems import trauma
from worldseed.ui.field_style import CREAM, GOLD
from .health_pages import TABS, draw_pages
from worldseed.ui.town_windows import label

JADE=(130,203,178)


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


def _show(t,sim,tab,slot,part,index,note,from_pack,care=None):
    from .gear_browser import draw_slots, draw_fittings
    from .health_chart import care_menu
    pg=t.pg
    state=sim.state
    gear=tab=='Gear'
    t._current_presentation='character_sheet'
    panel='inventory_unified' if from_pack else 'gear' if gear else 'character'
    domain='Equipment' if gear else 'Health'
    x,y,w,h,cx,cy,cw=t._floating_feature_shell(panel,domain,state.player_name,show_heading=False)
    t._panel_reset_input_regions()
    vit=sim.entities.get(sim.player_id,Vitals)
    if gear:
        from .leatherwork import button
        footer=pg.Rect(cx,y+h-130,cw,110)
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
        label(t,note or hint,pg.Rect(cx,area.bottom+2,cw,26),GOLD if note else CREAM,center=True)
    else:
        cmds=draw_pages(t,sim,vit,tab,pg.Rect(cx,cy,cw,y+h-14-cy),part,index,note)
    menu=care_menu(t,sim,care,t._live_bounds) if care else []
    pg.display.flip()
    t.clock.tick(120)
    return t.read_key(),cmds,menu


def character_panel(ctx,t,initial,nav=None):
    from .session import NavigationStack, RouteState
    from .health_chart import care_options, records_at, resolve_care
    from .widgets import view_text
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
        care=current if current.route_id=='wound_actions' else None
        parent=care.payload['parent'] if care else current
        key,targets,menu=_show(t,sim,tab,slot,parent.payload.get('part',''),parent.selected,note,from_pack,care)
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
        if care:
            if value in ('UP','DOWN') or value.startswith('UI_WHEEL:'):
                care.selected+=-1 if value=='UP' or value.startswith('UI_WHEEL:-') else 1
                continue
            if value in ('ENTER','\r','\n'):
                value=menu[care.selected][1].removeprefix('UI_ACTION:')
            if value=='ESC':
                nav.back()
            elif value.startswith('care:'):
                item=value.removeprefix('care:')
                wound=care.payload['wound']
                nav.back()
                command=resolve_care(sim,wound,item) if item in care_options(sim,wound) else None
                if command:
                    sim.execute(command)
                    note=sim.log[-1].message if sim.log else ''
                else:
                    note='Treatment no longer available.'
            continue
        if value.startswith('sheet:') or value=='\t':
            if tab!='Gear':
                tab=value[6:] if value.startswith('sheet:') else TABS[(TABS.index(tab)+1)%len(TABS)]
                if current is not route:nav.back()
                route.selected=0
        elif value.startswith('slot:') and value[5:] in SLOTS:
            slot=value[5:]
            current.selected=0
        elif value.startswith(('part:','mark:')) and value.split(':')[1] in trauma.REGIONS:
            part=value.split(':')[1]
            records=records_at(sim.state,part,tab=='Internal')
            index=next((i for i,record in enumerate(records) if record is targets.get(value)),0)
            if current is not route:nav.back()
            nav.push(RouteState('part',part,selected=index,payload={'part':part}))
        elif tab in ('External','Internal') and (value.startswith('care_for:') or
                                                value in ('inspect:focus','ENTER','\r','\n')):
            key=value.removeprefix('care_for:') if value.startswith('care_for:') else 'inspect:focus'
            wound=targets.get(key)
            if wound is not None:
                origin=t._last_mouse if value.startswith(('care_for:','inspect:')) else t._live_bounds.center
                nav.push(RouteState('wound_actions','Wound care',payload={
                    'wound':wound, 'parent':current, 'origin':origin}))
        elif value in ('prev','next','LEFT','RIGHT') or value.startswith('UI_WHEEL:'):
            current.selected+=-1 if value in ('prev','LEFT') or value.startswith('UI_WHEEL:-') else 1
        elif value=='history':
            child=nav.push(RouteState(value,'Meal history'))
            view_text(t,diet_history(sim),title=child.title,state=child)
            nav.back()
        elif tab=='Gear' and value in targets:
            command=targets[value]
            if slot=='hand' and value=='fit':
                from .hand_picker import choose_hand
                command=choose_hand(sim,t,command.item_id)
                if not command:continue
            sim.execute(command)
            note=sim.log[-1].message if sim.log else ''
            current.selected=0
