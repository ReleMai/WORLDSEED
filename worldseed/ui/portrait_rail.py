"""Modeless player and soundtrack panels attached to the two field rails."""
from functools import lru_cache
from time import monotonic
from .field_style import ART, CREAM, GOLD, RULE, DEEP, SELECT, face, tile
from .forester_hud import label
from worldseed.systems import moodlets
from worldseed.systems.pack_load import current
from worldseed.systems.progression import summary

TITLES = {
    "road": ("Birch Trail","The Salt Road","Ford at Dawn","Wayfarers","Over the Pass"),
    "church": ("Beneath the Arches","A Hundred Candles","Vespers"),
    "room": ("Pine and Peg","Strings at Supper","Stone and Water"),
    "inn": ("The Last Tankard","Seven Paces"),
    "fish": ("Still Water","Reed Beds"), "cave": ("Deep Earth","Under Slate","Hollows"),
    "fight": ("Draw Steel","The Watch","To Arms","Unbroken"), "harbor": ("Safe Harbor",)}
ICONS = dict(ale="small_ale",coin="copper_coin",clay="clay_pot",sword="iron_sword",heart="red_wine",bread="rustic_bread",key="key",
             slip="clay",shards="component_ceramic_shards",vase="wheel_petal_vase",
             stride="walking_boot",pack="basket",weight="stone",
             hammer="smith_hammer",ingot="iron_bloom",
             cup="wheel_reed_cup",chalice="wheel_spiral_chalice",
             water="waterskin",boot="leather_bracers",wound="bandage",eye="lockpick",
             moon="moonmint_cooler",snow="water_flask",fire="flame_arrow")


@lru_cache(maxsize=48)
def _icon(name,size):
    import pygame as pg
    path=ART/"sprites"/"items"/(ICONS[name]+".png")
    return pg.transform.scale(pg.image.load(str(path)),(size,size))


def _button(t,rect,title,token,selected=False):
    tile(t,rect,selected,hover=rect.collidepoint(t._last_mouse))
    label(t,rect,title,14,GOLD if selected else CREAM)
    t._pointer_targets.append((rect,'RAIL:'+token))


def draw(t,sim,vitals,status,clock):
    pg=t.pg
    # Interior previews may only supply a clock label. Don't guess expiry times.
    minute = getattr(sim.clock, "minute", None)
    moods = (tuple(moodlets.needs(vitals)) if minute is None
             else moodlets.active(sim.state, vitals, minute,load=current(sim)))
    x,y=status.x+5,status.bottom+4
    cap=min(8,max(1,(t.screen.get_width()//3)//38))
    for i,mood in enumerate(moods[:cap]):
        box=pg.Rect(x+i*38,y,34,34)
        tile(t,box)
        color=(234,115,84) if min(mood.vigor,mood.charm)<0 else (112,211,163)
        pg.draw.rect(t.screen,color,box,2,border_radius=5)
        t.screen.blit(_icon(mood.icon,26),(box.x+4,box.y+3))
        t._hud_tooltips.append((box,mood.title,mood.description()))
        t._pointer_targets.append((box,'RAIL:sheet'))
    sound=getattr(t,'_local_sound',None)
    panel=getattr(t,'_rail_panel','')
    if sound and hasattr(sound,'score'):
        r=pg.Rect(clock.right-92,clock.bottom+4,88,28)
        _button(t,r,'Music','music',panel=='music')
        pg.draw.circle(t.screen,GOLD,(r.x+12,r.y+17),3)
        pg.draw.lines(t.screen,GOLD,False,[(r.x+14,r.y+17),(r.x+14,r.y+8),(r.x+19,r.y+10)],2)
        if panel=='music':
            score=sound.score
            area=pg.Rect(clock.right-328,r.bottom+3,324,145)
            tile(t,area)
            t._field_regions.append(area)
            t._pointer_targets.append((area,'RAIL:hold'))
            name=TITLES[score.group][score.index[score.group]-1] if score.group else 'No track'
            seconds=int(score.track.get_length()) if score.track else 0
            label(t,pg.Rect(area.x+6,area.y+7,312,25),f"{name}   /   {seconds//60}:{seconds%60:02d}",17,GOLD,title=True)
            for i,(text,token) in enumerate((('Previous','prev'),('Play' if score.paused else 'Pause','pause'),('Next','next'))):
                _button(t,pg.Rect(area.x+9+103*i,area.y+37,99,29),text,token)
            _button(t,pg.Rect(area.x+10,area.y+70,40,29),'−','down')
            _button(t,pg.Rect(area.right-50,area.y+70,40,29),'+','up')
            label(t,pg.Rect(area.x+52,area.y+70,220,29),f"Music volume    {round(score.volume*100)}%",14)
            active=getattr(t,'display_options',{}).get("background_audio",False)
            _button(t,pg.Rect(area.x+9,area.y+104,306,31),'Audio while minimized    '+('On' if active else 'Off'),'background',active)
    if panel!='sheet':
        return
    from worldseed.entities.components import Identity
    from worldseed.systems.justice import notoriety
    from worldseed.presentation.character_models import player_look
    from worldseed.presentation.conversation_art import conversation_portrait
    who=sim.entities.try_get(sim.player_id,Identity)
    cell=sim.settlement_physicalization.cell_at(sim.player_pos)
    town=sim.state.settlements.get(cell.settlement_id) if cell else None
    stats=summary(sim.state)
    h=min(468,t.screen.get_height()-y-46)
    area=pg.Rect(x,y+39,min(403,t.screen.get_width()-x-8),h)
    tile(t,area)
    t._field_regions.append(area)
    t._pointer_targets.append((area,'RAIL:hold'))
    _button(t,pg.Rect(area.right-36,area.y+6,30,27),'×','sheet')
    t.screen.blit(conversation_portrait(player_look(sim.state),100),(x+13,area.y+12))
    job=sim.state.player_employment.get("title")
    if not job:
        job=next((r.household_notes["occupation"] for r in sim.state.casing_intel.values()
                  if r.owner_uid=="player" and r.household_notes.get("occupation")),None)
    age=who.age if who else Identity(sim.state.player_name).age+sim.clock.year-1
    labels=[sim.state.player_name,f"Level {stats.level}    ·    {(job or getattr(who,'occupation','wanderer')).title()}",
            f"Age {age}    ·    {stats.xp} / {stats.needed} XP"]
    for i,title in enumerate(labels):
        label(t,pg.Rect(x+121,area.y+15+29*i,area.w-159,29),title,19 if not i else 15,GOLD if not i else CREAM,title=not i,left=True)
    info=[(town.name+f"    ·    Notoriety {notoriety(sim.state,town.uid)}/100") if town else "Outside town jurisdiction",
          f"Health {vitals.hp}/{vitals.max_hp}     Stamina {vitals.stamina}     Pain {vitals.pain}",
          f"Impressions     Vigor {moodlets.bonus(moods,'vigor'):+d}     Charm {moodlets.bonus(moods,'charm'):+d}"]
    for i,text in enumerate(info):
        label(t,pg.Rect(x+14,area.y+117+25*i,area.w-28,24),text,15,GOLD if i==2 else CREAM,left=True)
    count=max(1,(h-238)//42)
    offset=min(getattr(t,'_mood_start',0),max(0,len(moods)-count))
    for i,m in enumerate(moods[offset:offset+count]):
        line=pg.Rect(x+14,area.y+202+i*42,area.w-28,19)
        label(t,line,m.title,15,GOLD,left=True)
        label(t,line.move(0,18),m.description(),13,CREAM,left=True)
    if len(moods)>count:
        for i,text in enumerate(('Earlier','More')):
            _button(t,pg.Rect(x+14+i*100,area.bottom-32,92,26),text,text)


def click(t,token):
    from .startup_options import change_option
    if token in ('music','sheet'):
        t._rail_panel = '' if getattr(t,'_rail_panel','')==token else token
        t._mood_start = 0
    elif token in ('Earlier','More'):
        t._mood_start=max(0,getattr(t,'_mood_start',0)+(1 if token=='More' else -1))
    elif token in ('up','down','background'):
        change_option(t,'background_audio' if token=='background' else 'music',-1 if token=='down' else 1)
    elif token!='hold':
        t._local_sound.score.control(t._local_sound,token,monotonic())


def sound_arc(t, snapshot, cue, viewport):
    from math import pi
    from worldseed.presentation.floor_cutaway import player_projection
    x,y,h=player_projection(snapshot)
    angle=-('E','SE','S','SW','W','NW','N','NE').index(cue.split()[-1])*pi/4
    for k in range(3):
        radius=int(h*.58)+11+6*k
        area=t.pg.Rect(0,0,2*radius,2*radius)
        area.center=(round(x+viewport.x),round(y+viewport.y-h/2))
        t.pg.draw.arc(t.screen,(GOLD,CREAM,RULE)[k],area,angle-.39,angle+.39,3-k)
