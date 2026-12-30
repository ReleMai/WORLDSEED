"""Index spreads and illustrated chapters of the player's skill manual."""
from worldseed.systems import skills, progression
from worldseed.systems.skill_catalog import SKILLS, ATTRIBUTES
from .book_spread import typeset, paragraphs, _label
from .field_style import face, diamond
from .skill_binding import INK, RED, GREEN, FAINT, RULE, flourish, link, plate

# A pair of facing sections per category. Only the index groups are editorial.
# A skill always retains its original save key and governing attribute.
CATEGORIES = {
    'Combat': ('Arms','Tactics'),
    'Crafting': ('Crafting','Metalwork'),
    'Materials': ('Textiles','Stone & clay'),
    'Outdoors': ('Outdoors','Hunt & fish'),
    'Hearth': ('Food & drink','Medicine'),
    'Society': ('Social','Study'),
}
TABS = tuple(CATEGORIES)
FOLIO_TABS = (*TABS, 'Attributes')
GROUPS = {group:tuple(s.key for s in SKILLS.values() if s.group==group)
          for pair in CATEGORIES.values() for group in pair}
COMBAT = tuple(s.key for s in SKILLS.values() if s.group=='Combat')
GROUPS.update(Arms=COMBAT[:10], Tactics=COMBAT[10:])
CHAPTERS = {tab:GROUPS[a]+GROUPS[b] for tab,(a,b) in CATEGORIES.items()}

PLATES = {
    'Arms':'steel_sword', 'Tactics':'hunting_reflex_bow', 'Crafting':'claw_hammer',
    'Metalwork':'iron_heater_shield','Textiles':'leather_vest','Stone & clay':'geologists_hammer',
    'Food & drink':'bread','Medicine':'bandage','Outdoors':'felling_axe',
    'Hunt & fish':'largemouth_bass','Social':'copper_coin','Study':'book',
}
TOOLS = {
    'melee':'iron_sword','shield':'iron_heater_shield','unarmed':'leather_glove',
    'axes':'stone_axe','knives':'bone_hunting_knife','spears':'barbed_hunting_spear',
    'clubs':'club','staves':'horn_shod_staff','war_picks':'iron_pick',
    'slings':'weighted_hide_sling','throwing':'fishing_spear','precision':'wood_arrow',
    'power_attacks':'felling_axe','evasion':'walking_boot','marksmanship':'short_bow',
    'carpentry':'claw_hammer','construction':'mason_hand_hammer',
    'salvaging':'broken_chain_link','smithing':'iron_sword','mining':'steel_pick',
    'cooking':'wooden_bowl','survival':'stone_knife','athletics':'walking_boot',
    'lockpicking':'lockpick','stealth':'leather_hood','swimming':'reed_bundle','naturalism':'plantain_leaf','foraging':'barley',
    'farming':'harvest_sickle','hunting':'short_bow','field_dressing':'antler_skinning_knife',
    'butchery':'stone_knife','fishing':'jointed_fishing_rod','medicine':'bandage',
    'conversation':'wooden_bowl','persuasion':'book','intimidation':'club','lying':'torn_leather_pouch',
    'listening':'leather_hood',
    'manipulation':'bead_necklace','etiquette':'bread','linguistics':'parchment',
    'translation':'bookbinders_needle','arcana':'horn_shod_staff',
}


def illustration(sim,key,group):
    if key in TOOLS:
        return 'core:'+TOOLS[key]
    # Known products may illustrate a lesson. Unknown ones remain concealed.
    for rid in SKILLS[key].patterns:
        recipe=sim.registry.recipes.get(rid)
        if recipe and recipe.outputs and sim.crafting.recipe_is_discovered(rid):
            return next(iter(recipe.outputs))
    return 'core:'+PLATES[group]


def _row(term,box,number,title,score,token,active):
    pg,s=term.pg,term.screen
    hover=box.collidepoint(term._last_mouse)
    size=min(19 if box.w>=450 else 16,max(12,box.h-6))
    if active or hover:
        pg.draw.rect(s,(222,189,134) if hover else (232,205,157),box,border_radius=5)
        diamond(pg,s,box.left+5,box.centery,3,RED)
    inset=42 if box.w>=335 else 31
    ink=RED if active or hover else INK
    _label(term,str(number).zfill(2),(box.x+10,box.centery),size-1,RED,bold=True)
    font=face(term,size,bold=active)
    pips = box.w >= 350 and score.isdigit()
    image=font.render(term._fit_ui_text(title,font,box.w-inset-(144 if pips else 49)),True,ink)
    dest=image.get_rect(midleft=(box.x+inset,box.centery))
    s.blit(image,dest)
    if pips:
        for j in range(10):
            diamond(pg,s,box.right-135+j*10,box.centery,4,GREEN if j<int(score) else (176,145,95))
    else:
        for x in range(dest.right+12,box.right-44,7):
            pg.draw.circle(s,(158,123,81),(x,box.centery+4),1)
    _label(term,score,(box.right-20,box.centery),size,GREEN,43,bold=True,center=True)
    term._ui_target(box,token)


def _page_header(term,page,group,caption,top):
    size=min(top-13,84)
    x=page.x+size//2+3
    plate(term,(x,page.y+top//2-3),size,'core:'+PLATES[group],wreath=False)
    px=x+size//2+10
    _label(term,caption,(px,page.y+top//2-15),12 if top<85 else 14,RED,page.right-px,bold=True)
    _label(term,group,(px,page.y+top//2+8),20 if page.w<340 else 29,GREEN,page.right-px,display=True)
    flourish(term,page,page.y+top)


def index(term,sim,route,pages):
    data=route.payload
    tab=data['tab']
    left,right=pages
    groups=CATEGORIES[tab]
    rows=CHAPTERS[tab]
    top=max(52,min(99,left.h//6))
    area=left.h-top-69
    capacity=max(1,area//(21 if left.h<480 else 24))
    count=max((len(GROUPS[g])+capacity-1)//capacity for g in groups)
    chosen=route.selected
    # Each leaf gets the same number of lines and turns together on narrow screens.
    split=len(GROUPS[groups[0]])
    page=(chosen if chosen<split else chosen-split)//capacity
    data.update(capacity=capacity,split=split,count=count,page=page)
    longest=max(len(GROUPS[g]) for g in groups)
    pitch=max(1,min(49,area//min(capacity,longest)))
    for side,group in enumerate(groups):
        rect=pages[side]
        caption=tab.upper()+'   /   INDEX' if not side else 'CHAPTERS    ·    RANK'
        _page_header(term,rect,group,caption,top)
        start=page*capacity
        keys=GROUPS[group]
        for i,key in enumerate(keys[start:start+capacity]):
            n=(split if side else 0)+start+i
            box=term.pg.Rect(rect.x,rect.y+top+12+pitch*i,rect.w,pitch)
            _row(term,box,n+1,SKILLS[key].title,str(sim.state.player_skills.get(key,0)),
                 'BOOK:row:'+str(n),n==chosen)
        if start>=len(keys):
            _label(term,'End of '+group,(rect.centerx,rect.centery),16,FAINT,rect.w,center=True,display=True)
        flourish(term,rect,rect.bottom-37)
    y=left.bottom-31
    side_width=min(left.w//2,173)
    size=13 if left.w<325 else 15
    link(term,term.pg.Rect(left.x,y,side_width,31),'BOOK:log','Training log',size=size)
    link(term,term.pg.Rect(left.right-side_width,y,side_width,31),'BOOK:words','Languages',size=size)
    if count>1:
        w=right.w//3
        if page:
            link(term,term.pg.Rect(right.x,y,w,31),'BOOK:prev','< Prev',size=size)
        if page+1<count:
            link(term,term.pg.Rect(right.right-w,y,w,31),'BOOK:next','Next >',size=size)
        _label(term,f'{page+1} / {count}',(right.centerx,y+15),size,FAINT,center=True)
    else:
        _label(term,'Select a chapter or press Enter',(right.centerx,y+15),size,FAINT,right.w,center=True)
    return rows


def footer(term,pages,selected,total):
    left,right=pages
    for box in pages:
        flourish(term,box,box.bottom-38)
    size=13 if left.w<315 else 16
    y=left.bottom-33
    for side,action in ((-1,'Previous'),(1,'Next')):
        if not 0<=selected+side<total:
            continue
        w=min(left.w//2,170)
        rect=term.pg.Rect(left.left if side<0 else right.right-w,y,w,32)
        title='< Previous' if side<0 else 'Next >'
        link(term,rect,'BOOK:'+action.lower(),title,size=size)
    w=min(left.w//2,141)
    link(term,term.pg.Rect(left.right-w,y,w,32),'BOOK:index','Index',size=size)
    _label(term,f'{selected+1}   /   {total}',(right.x+w//2,y+16),size,FAINT,center=True)


def _notes(term,route,area,body,size):
    """Keep all notes reachable. Reserve the leaf controls only when needed."""
    leaves=typeset(term,body,area.w,area.h,size)
    if len(leaves)>1:
        leaves=typeset(term,body,area.w,max(28,area.h-32),size)
        w=area.w//3
        y=area.bottom-27
        if route.scroll:
            link(term,term.pg.Rect(area.left,y,w,26),'BOOK:earlier','< Back',size=13)
        if route.scroll+1<len(leaves):
            link(term,term.pg.Rect(area.right-w,y,w,26),'BOOK:later','More >',size=13)
        _label(term,f'{min(route.scroll+1,len(leaves))} / {len(leaves)}',(area.centerx,y+12),
               13,FAINT,center=True)
    route.payload['last_page']=len(leaves)-1
    route.scroll=max(0,min(len(leaves)-1,route.scroll))
    paragraphs(term,leaves[route.scroll],area.x,area.y,size)


def chapter(term,sim,route,pages,entry):
    left,right=pages
    data=route.payload
    keys=CHAPTERS[data['tab']]
    key=keys[route.selected]
    group=next(g for g in CATEGORIES[data['tab']] if key in GROUPS[g])
    small=left.h<420 or left.w<343
    size=14 if small else 17 if left.w<570 else 19
    x=left.centerx
    header=f'{group.upper()}    /    CHAPTER  {route.selected+1:02d}'
    _label(term,header,(x,left.y+11),size-1,RED,left.w,bold=True,center=True)
    heading=23 if small else 35
    while heading>16 and face(term,heading,display=True).size(entry.title)[0]>left.w:
        heading-=1
    _label(term,entry.title,(x,left.y+(40 if small else 58)),heading,
           GREEN,left.w,display=True,center=True)
    lines=term._wrap_pixel_text(entry.action,face(term,size),left.w-16)
    line_h=face(term,size).get_linesize()+2
    top=73 if small else min(148,round(left.h*.21))
    radius=min(125,max(19,(left.h-top-line_h*len(lines)-108)//2))
    y=left.y+top+radius
    plate(term,(x,y),radius*2,illustration(sim,key,group))
    bottom=y+radius+44
    attr=SKILLS[key].attribute
    _label(term,f'Rank {entry.mark}   ·   {ATTRIBUTES[attr][0]} {skills.score(sim,attr)}',
           (x,bottom),size,RED,left.w,bold=True,center=True)
    for i,line in enumerate(lines):
        _label(term,line,(x,bottom+line_h*(i+1)),size,INK,left.w,center=True)
    _label(term,'Progress',(right.centerx,right.y+16),22 if small else 29,GREEN,
           right.w,display=True,center=True)
    rank=int(entry.mark)
    needed=skills.threshold(key,rank)
    xp=skills.points(sim.state,key)
    progress=min(1,xp/needed) if rank<10 else 1
    y=right.y+(44 if small else 59)
    _label(term,'Mastered' if rank>=10 else f'{xp} / {needed} XP',(right.x,y),size,RED,bold=True)
    label='Rank 10' if rank>=10 else f'Next rank   {rank+1}'
    _label(term,label,(right.right-53,y),size-1,FAINT,106,center=True)
    r=term.pg.Rect(right.x,y+16,right.w,6)
    term.pg.draw.rect(term.screen,(203,166,100),r,border_radius=3)
    r.w=round(progress*r.w)
    term.pg.draw.rect(term.screen,GREEN,r,border_radius=3)
    lower=right.bottom-82
    points=progression.summary(sim.state).talent_points
    link(term,term.pg.Rect(right.x,lower,right.w,35),'BOOK:talents',
         f'Talents  ·  {points} points  ·  Enter',main=True,size=size-1)
    if key == "salvaging":
        lower -= 39
        link(term,term.pg.Rect(right.x,lower,right.w,34),"BOOK:mastery",
             "Salvage mastery  [M]",size=size-1)
    area=term.pg.Rect(right.x,y+36,right.w,lower-y-43)
    _notes(term,route,area,entry.body,size)
    footer(term,pages,route.selected,len(keys))
    return keys


def annex(term,route,pages,rows):
    left,right=pages
    selected=route.selected=max(0,min(route.selected,len(rows)-1))
    entry=rows[selected]
    title=route.title
    for page,name,sub in ((left,title,'APPENDIX'),(right,entry.title,entry.subtitle)):
        _label(term,name,(page.centerx,page.y+13),20 if page.w<352 else 27,GREEN,page.w,center=True,display=True)
        _label(term,sub,(page.centerx,page.y+43),14,RED,page.w,center=True,bold=True)
        flourish(term,page,page.y+62)
    pitch=max(23,min(39,(left.h-120)//len(rows)))
    capacity=max(1,(left.h-120)//pitch)
    first=selected//capacity*capacity
    for i,row in enumerate(rows[first:first+capacity]):
        b=term.pg.Rect(left.x,left.y+72+pitch*i,left.w,pitch)
        _row(term,b,first+i+1,row.title,row.mark,'BOOK:row:'+str(first+i),first+i==selected)
    mastery = route.route_id=="salvage-mastery"
    if mastery:
        link(term,term.pg.Rect(right.x,right.bottom-83,right.w,34),"BOOK:buy",
             entry.action+"  /  Enter",main=True,size=14)
    _notes(term,route,term.pg.Rect(right.x,right.y+78,right.w,right.h-(166 if mastery else 125)),
           entry.body,15 if right.w<346 else 18)
    footer(term,pages,selected,len(rows))
    return rows
