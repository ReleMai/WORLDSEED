"""Body labels, hover readout and field care occupy the same diagnostic panel."""
from worldseed.entities.components import Inventory
from worldseed.sim.commands import TreatWoundCommand
from worldseed.systems import trauma
from worldseed.presentation.injury_marks import internal_injury, priority
from .body_chart import draw_chart, injury_flags
from .field_style import CREAM, GOLD, RULE, diamond, tile
from .town_windows import label

ROWS=(('head','chest','right_arm','right_hand','right_leg','right_foot'),
      ('neck','abdomen','left_arm','left_hand','left_leg','left_foot'))
RUST=(244,135,101)
MUTED=(153,181,173)
JADE=(133,208,180)


def part_name(part):
    return part.replace('_',' ').title()


def part_records(state,part,internal):
    wounds=[w for w in state.player_wounds if w.get('part')==part]
    if internal:
        wounds.sort(key=lambda w:not internal_injury(w))
    return wounds


def summary(wound,internal):
    if internal and wound.get('organ_damage'):
        name=wound.get('organ','organ').title()+' damage'
    elif internal:
        name='Fracture' if wound.get('fracture') else 'Deep injury'
    elif wound.get('scar') and not wound.get('severity'):
        name='Scar'
    else:
        name=wound.get('type','wound').title()
    if wound.get('bleeding'):
        return f'{name}   ·   Bleeding {wound["bleeding"]}'
    for key in ('infection','splinted','bandaged','cleaned'):
        if wound.get(key):
            return name+'   ·   '+('Infected' if key=='infection' else key.title())
    return name


def records_at(state, part, internal):
    """Keep recovery history intact while limiting the bone layer to internal records."""
    return [w for w in part_records(state,part,internal) if not internal or internal_injury(w)]


def draw_health(t, area, sim, internal, part, index, targets):
    pg=t.pg
    state=sim.state
    width=(area.w-min(area.w//3, max(140, area.h//2+32)))//2-10
    center=pg.Rect(area.x+width+10,area.y,area.w-2*width-20,area.h)
    records=records_at(state,part,internal)
    focus=records[index%len(records)] if records else None
    flags=injury_flags(state.player_wounds,internal)
    if focus:
        flags[part]=focus
    for side,rows in enumerate(ROWS):
        pitch=area.h//len(rows)
        for i,key in enumerate(rows):
            box=pg.Rect(area.x if not side else area.right-width,area.y+i*pitch,width,pitch-3)
            t._ui_target(box,'UI_ACTION:part:'+key)
            if key in flags:
                targets['part:'+key]=flags[key]
    hover=draw_chart(t,center,state,internal,part,focus,targets)
    for side,rows in enumerate(ROWS):
        for i,key in enumerate(rows):
            box=pg.Rect(area.x if not side else area.right-width,area.y+i*pitch,width,pitch-3)
            tile(t,box,key==part,hover=hover==key,raised=True)
            hp=state.player_body_parts.get(key,100)
            injury=flags.get(key)
            tone=RUST if injury or hp<60 else JADE
            inner=box.inflate(-20,0)
            title=pg.Rect(inner.x,box.y+max(0,(box.h-(47 if box.h>=52 else 25))//2),
                          inner.w-44,min(23,box.h-6))
            if injury:
                diamond(pg,t.screen,title.left+4,title.centery,4,RUST)
                title.x+=13
                title.w-=13
            size=16 if width>=228 and box.h>=46 else 13
            label(t,part_name(key),title,GOLD if key in (part,hover) else CREAM,size=size,bold=True)
            label(t,f'{hp}%',pg.Rect(inner.right-43,title.y,44,title.h),tone,size=size-1,bold=True,center=True)
            if box.h>=52:
                hint=summary(injury,internal) if injury else ('No internal injury' if internal else 'Intact')
                label(t,hint,pg.Rect(inner.x,title.bottom,inner.w,17),RUST if injury else MUTED,size=13)
            track=pg.Rect(inner.x,box.bottom-6,inner.w,3)
            pg.draw.rect(t.screen,RULE,track)
            track.w=track.w*max(0,min(100,hp))//100
            pg.draw.rect(t.screen,tone,track)
    return hover


def health_status(sim,part,internal=False):
    hp=sim.state.player_body_parts.get(part,100)
    count=len(records_at(sim.state,part,internal))
    return f'{part_name(part)}    {hp}/100    ·    {count} wound'+('s' if count!=1 else '')


def detail(t,sim,box,part,index,internal,targets):
    """Keep the chart still while the lower strip inspects a selected injury."""
    pg=t.pg
    state=sim.state
    tile(t,box)
    inner=box.inflate(-22,-6)
    records=records_at(state,part,internal) if part else []
    if not part:
        urgent=max(injury_flags(state.player_wounds,internal).values(),key=priority,default=None)
        if urgent:
            part=urgent['part']
            records=[urgent]
    if not records:
        group=trauma.armor_group(part)
        if part:
            title=health_status(sim,part,internal)
            line=f'{group.title()} impairment   {trauma.impairment(state.player_wounds,group)}%'
        else:
            title='No internal wounds' if internal else 'No wounds recorded'
            line='See Illness & Recovery for current rest conditions.'
        label(t,title,pg.Rect(inner.x,inner.y,inner.w,inner.h//2),JADE,bold=True,center=True)
        label(t,line,pg.Rect(inner.x,inner.centery,inner.w,inner.h//2),CREAM,size=14,center=True)
        return
    index%=len(records)
    wound=records[index]
    targets['inspect:focus']=wound
    t._ui_target(box,'UI_ACTION:inspect:focus')
    zoom=getattr(t,'_wound_zoom',None)
    if zoom and inner.w>=680 and inner.h>=64:
        size=min(90,inner.h-4)
        t.screen.blit(pg.transform.smoothscale(zoom,(size,size)),(inner.x,inner.centery-size//2))
        inner.x+=size+12
        inner.w-=size+12
    if len(records)>1:
        x=inner.right-105
        inner.w-=115
        t._button((x,inner.centery-13,29,26),'<','UI_ACTION:prev')
        label(t,f'{index+1}/{len(records)}',pg.Rect(x+29,inner.centery-12,47,24),size=13,center=True)
        t._button((x+76,inner.centery-13,29,26),'>','UI_ACTION:next')
    title=f'{part_name(part)}   ·   {summary(wound,internal)}'
    severity=f'Severity {wound.get("severity",0)}   ·   {wound.get("age_hours",0)} h old'
    signs=[wound.get('tissue','tissue').title(),f'Infection {wound.get("infection",0)}',
           f'Scar {wound.get("scar",0)}%',f'Impairment {trauma.impairment(state.player_wounds,trauma.armor_group(part))}%']
    if internal and wound.get('organ_damage'):
        signs.insert(1, f"Damage {wound['organ_damage']}")
    if wound.get('fracture'):
        signs.append('Splinted' if wound.get('splinted') else 'Unbraced')
    signs.extend(k.title() for k in ('cleaned','bandaged') if wound.get(k))
    label(t,title,pg.Rect(inner.x,inner.y,inner.w-164,inner.h//2),RUST,bold=True,size=14)
    label(t,severity,pg.Rect(inner.right-164,inner.y,164,inner.h//2),GOLD,size=13,center=True)
    label(t,'   ·   '.join(signs),pg.Rect(inner.x,inner.centery,inner.w,inner.h//2),size=13)


def care_options(sim,wound):
    """Check identity as well as supplies on each refresh of the context menu."""
    if not any(record is wound for record in sim.state.player_wounds):
        return {}
    inv=sim.entities.get(sim.player_id,Inventory)
    return {iid:(action,inv.count(iid)) for iid,action in trauma.treatments(wound)
            if inv.count(iid)>0 and iid in sim.registry.items}


def care_menu(t,sim,route,bounds):
    wound=route.payload['wound']
    title=part_name(wound['part'])+'   ·   '+wound.get('type','wound').title()
    options=care_options(sim,wound)
    subtitle=f"Severity {wound.get('severity',0)}   ·   Choose a treatment" if options else 'No viable actions'
    actions=[(f'{verb}   ·   {sim.registry.items[iid].name} ×{n}', 'UI_ACTION:care:'+iid)
             for iid,(verb,n) in options.items()]
    actions.append(('Back','ESC'))
    route.selected%=len(actions)
    origin=route.payload['origin']
    box=t.pg.Rect(origin[0]+6,origin[1]+6,min(bounds.w-16,312),68+len(actions)*36)
    box.clamp_ip(bounds.inflate(-12,-12))
    # An outside click dismisses only this menu, never the panel beneath it.
    t._ui_target(bounds,'ESC')
    t._ui_target(box,'UI_REDRAW')
    t._paint_action_popup(origin,box,title,actions,subtitle=subtitle,opening=False,
                          selected=route.selected)
    return actions


def resolve_care(sim,wound,iid):
    # The world runs beneath this panel. Resolve identity again before acting.
    index=next((i for i,w in enumerate(sim.state.player_wounds) if w is wound),None)
    if index is not None and iid in dict(trauma.treatments(wound)):
        return TreatWoundCommand(sim.player_id,index,iid)
