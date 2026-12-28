"""Body labels, hover readout and field care occupy the same diagnostic panel."""
from worldseed.entities.components import Inventory
from worldseed.sim.commands import TreatWoundCommand
from worldseed.systems import trauma
from .body_chart import draw_chart, injury_flags
from .field_style import CREAM, GOLD, RULE, tile
from .town_windows import label

ROWS=(('head','chest','right_arm','right_hand','right_leg','right_foot'),
      ('neck','abdomen','left_arm','left_hand','left_leg','left_foot'))
RUST=(244,135,101)
JADE=(133,208,180)


def part_name(part):
    return part.replace('_',' ').title()


def draw_health(t,area,sim,internal,part):
    pg=t.pg
    width=area.w//3
    center=pg.Rect(area.x+width+9,area.y,area.w-2*width-18,area.h-4)
    pitch=area.h//len(ROWS[0])
    for side,rows in enumerate(ROWS):
        for i,key in enumerate(rows):
            box=pg.Rect(area.x if not side else area.right-width,area.y+i*pitch,width,pitch-5)
            t._ui_target(box,'UI_ACTION:part:'+key)
    hover=draw_chart(t,center,sim.state,internal,part)
    flags=injury_flags(sim.state.player_wounds,internal)
    for side,rows in enumerate(ROWS):
        pitch=area.h//len(rows)
        for i,key in enumerate(rows):
            box=pg.Rect(area.x if not side else area.right-width,area.y+i*pitch,width,pitch-5)
            tile(t,box,key==part,hover=hover==key,raised=True)
            hp=sim.state.player_body_parts.get(key,100)
            injury=flags.get(key)
            tone=RUST if injury or hp<60 else JADE
            inner=box.inflate(-24,-8)
            title=pg.Rect(inner.x,inner.y,inner.w-53,23)
            label(t,part_name(key),title,GOLD if key in (part,hover) else CREAM,size=16,bold=True)
            label(t,f'{hp}%',pg.Rect(inner.right-50,title.y,52,23),tone,size=15,bold=True,center=True)
            if inner.h>=49:
                if internal:
                    hint='Fracture' if injury and injury.get('fracture') else 'Internal damage' if injury else 'No internal injury'
                else:
                    hint=injury.get('type','Wound').title() if injury else 'No wounds'
                label(t,hint,pg.Rect(inner.x,inner.y+21,inner.w,20),RUST if injury else (153,181,173),size=13)
            track=pg.Rect(inner.x,inner.bottom-5,inner.w,4)
            pg.draw.rect(t.screen,RULE,track)
            track.w=int(track.w*max(0,min(100,hp))/100)
            pg.draw.rect(t.screen,tone,track)
    return hover


def health_status(sim,part):
    hp=sim.state.player_body_parts.get(part,100)
    wounds=[w for w in sim.state.player_wounds if w.get('part')==part]
    return f'{part_name(part)}    {hp}/100    ·    {len(wounds)} wound'+('s' if len(wounds)!=1 else '')


def detail(t,sim,rect,part,index,internal):
    pg=t.pg
    tile(t,rect)
    x,y,w,h=rect.inflate(-26,-10)
    wounds=[w for w in sim.state.player_wounds if w.get('part')==part]
    # Keep all records reachable. Put the chosen view's injuries first.
    if internal:wounds.sort(key=lambda q:not bool(injury_flags([q],True)))
    label(t,health_status(sim,part),pg.Rect(x,y,w-127,22),GOLD,bold=True)
    impairment=trauma.impairment(sim.state.player_wounds,trauma.armor_group(part))
    if not wounds:
        label(t,'No recorded injuries here.',pg.Rect(x,y+25,w,22),JADE)
        label(t,f'{trauma.armor_group(part).title()} impairment   {impairment}%',pg.Rect(x,y+49,w,22))
        return {}
    index%=len(wounds)
    if len(wounds)>1:
        t._button((x+w-119,y,34,24),'<','UI_ACTION:prev')
        label(t,f'{index+1}/{len(wounds)}',pg.Rect(x+w-84,y,48,24),center=True)
        t._button((x+w-34,y,34,24),'>','UI_ACTION:next')
    wound=wounds[index]
    parts=[wound.get('type','wound').title(),wound.get('tissue','tissue').title(),
           f"Severity {wound.get('severity',0)}", f"{wound.get('age_hours',0)} h old"]
    if wound.get('fracture'):parts.append('Fracture · '+('splinted' if wound.get('splinted') else 'unbraced'))
    if wound.get('organ_damage'):parts.append(f"{wound.get('organ','Organ').title()} damage {wound['organ_damage']}")
    label(t,'   ·   '.join(parts),pg.Rect(x,y+21,w,21),RUST,bold=True,size=14)
    fields=[f"{k.title()} {wound.get(k,0)}" for k in ('bleeding','infection','scar')]
    fields.append(f'Impairment {impairment}%')
    fields.extend(k.title() for k in ('cleaned','bandaged') if wound.get(k))
    label(t,'   ·   '.join(fields),pg.Rect(x,y+43,w,20),size=14)
    options=list(trauma.treatments(wound))
    if not options:
        label(t,'No field treatment needed.',pg.Rect(x,y+h-29,w,28),JADE)
        return {}
    width=w//len(options)
    inv=sim.entities.get(sim.player_id,Inventory)
    commands={}
    for i,(iid,verb) in enumerate(options):
        n=inv.count(iid)
        name=sim.registry.items[iid].name
        key='care:'+iid
        t._button((x+i*width,y+h-30,min(width-5,265),29),f'{verb} · {name} ({n})','UI_ACTION:'+key,enabled=n>0)
        if n:commands[key]=(wound,iid)
    return commands


def resolve_care(sim,wound,iid):
    # The world runs beneath this panel. Resolve identity again before acting.
    index=next((i for i,w in enumerate(sim.state.player_wounds) if w is wound),None)
    if index is not None and iid in dict(trauma.treatments(wound)):
        return TreatWoundCommand(sim.player_id,index,iid)
