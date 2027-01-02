"""Read-only scenario plates, sourced from the title gallery and real starter kits."""
from worldseed.systems import night_start, workshop_start
from .new_world import MODES
from .title_theme import GOLD, IVORY, JADE, LINE, MUTED, button_frame


# Plate, focus, starting circumstances and a concrete first objective.
SCENES = {
    'wilderness': ('01.jpg', 'Survival',
                   'You start alone with an empty pack. There are no shops or beds out here.',
                   'Collect loose stone and branches. Make a knife and find water before nightfall.'),
    'village': ('02.jpg', 'Village life',
                'Arrive empty-handed near a village. You speak the local language and can ask for work.',
                'Read the town board. Gather supplies for a neighbour and collect your first pay.'),
    workshop_start.POTTER: ('02.jpg', 'Village craft',
                           'You speak the local language. Your cottage has a bed, chest, pottery wheel and kiln.',
                           'Right-click the wheel to shape your clay. Fire the finished piece in your kiln.'),
    night_start.ORIGIN: ('03.jpg', 'Night chase',
                         'It’s 10 PM. You wake bruised, without clothes or tools. Monsters are already hunting you.',
                         'Break their line of sight behind trees. Stay out of reach until sunrise.'),
    'bandit': ('04.jpg', 'Outlaw life',
               'You belong to a road crew. You have a hooked blade, lockpicks and a crew jerkin. The watch knows your colours.',
               'Meet your captain in camp. Ask the fence about jobs before heading into town.'),
    'capital': ('05.jpg', 'City life',
                'Start at the city gates with an empty pack and fluency in the local language.',
                'Visit the market, meet a caravan leader and look for work on the city board.'),
}
WORKSHOPS = {'Carpenter':'06.jpg', 'Fisherman':'07.jpg', 'Blacksmith':'08.jpg',
             'Alchemist':'09.jpg', 'Farmer':'10.jpg'}


def description(draft):
    if draft.origin != workshop_start.ORIGIN:
        return SCENES[draft.origin]
    t = draft.trade
    station = t.fixture.replace('_', ' ')
    task = {
        'Carpenter': 'Equip your stone knife and make a storage box at your sawbench.',
        'Fisherman': 'Equip your stone knife to smoke the bass. Switch to the rod to fish.',
        'Blacksmith': 'Smelt your ore, carry the crucible to the mold with tongs, then heat, hammer and quench your first piece.',
        'Alchemist': 'Grind herbs with your ceramic pestle to make an apothecary tonic.',
        'Farmer': 'Mill the wheat in your pack into flour. Save your seeds for planting.',
    }[t.name]
    return (WORKSHOPS[t.name], t.name,
            f'Your shop has a bed, chest and {station}. You have tools, {workshop_start.COPPER} copper and the guilds’ trust.',
            task)


def world(art, menu, rows, selected):
    d, pg, box = menu.draft, art.pg, art.box
    for i, row in enumerate(rows[:2]):
        y = 128 + i*59
        art._row(menu,row,i,i,i==selected,box(38,y,377,51))
        art.button(box(422,y,100,51), 'Roll', 'UI_ACTION:name' if i==0 else 'UI_ACTION:roll')
    art.text('Scenario', box(38,270,0,0).topleft, 23, GOLD, serif=True)
    art.text('Choose where you begin', box(517,270,0,0).topleft, 17, MUTED, align='midright')
    for i, (key, label) in enumerate(MODES.items()):
        last = i == len(MODES)-1 and i%2 == 0
        rect = box(38+(i%2)*246,297+(i//2)*43,484 if last else 238,38)
        active = key == d.origin
        hot = rect.collidepoint(art.term._last_mouse)
        ornaments = active and art.font(18,True).size(label)[0] <= rect.w-2*rect.h
        pad = button_frame(pg, art.screen, rect, active=active, ornaments=ornaments,
                           fill=JADE if hot else None, outline=IVORY if hot and not active else None)
        art.text(label, rect.center, 18, GOLD if active else IVORY,
                 serif=True, align='center', limit=rect.w-2*pad)
        art.term._ui_target(rect, f'UI_ACTION:adjust:2:{key}')
    if d.origin == workshop_start.ORIGIN:
        art._row(menu,rows[3],3,3,selected==3,box(38,469,484,47))
    else:
        clothes = d.appearance.get('clothes','None').replace('_',' ').title()
        art.text('Starting clothes', box(40,492,0,0).topleft, 18, MUTED)
        art.text(clothes, box(517,492,0,0).topleft, 18, IVORY, align='midright')
    filename, focus, arrival, objective = description(d)
    rect = box(551,128,411,192)
    from .gatehouse import plate
    art.screen.blit(plate(pg, 'sc'+str(int(filename[:2])), rect.size), rect)
    pg.draw.rect(art.screen, LINE, rect, 1)
    art.text(MODES[d.origin], box(551,350,0,0).topleft, 24, GOLD, serif=True)
    art.text(focus, box(962,350,0,0).topleft, 18, MUTED, align='midright')
    art.block(arrival,551,385,411,size=19,color=IVORY,lines=4)
    art.text('First steps',box(551,488,0,0).topleft,21,GOLD,serif=True)
    art.block(objective,551,522,411,size=18,color=IVORY,lines=4)
