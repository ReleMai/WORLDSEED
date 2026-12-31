"""Four observational pages for the player's field health chart."""
from worldseed.systems import metabolism, trauma
from worldseed.systems.recovery import rest_conditions
from .field_style import CREAM, GOLD, RULE, SELECT, TIDE, face, tile
from .guild_art import icon, frame
from .health_chart import JADE, MUTED, RUST, detail, draw_health, health_status
from .town_windows import label


TABS = ('External', 'Internal', 'Nutrition', 'Recovery')
TITLES = ('External Wounds', 'Internal Wounds', 'Nutrition', 'Illness & Recovery')
GROUPS = ('protein', 'vegetable', 'grain', 'fruit', 'fats')


def _tabs(t, box, tab):
    pg = t.pg
    for i, (page, title) in enumerate(zip(TABS, TITLES)):
        tab_box = pg.Rect(box.x + i * box.w // 4, box.y, box.w // 4 - 3, box.h)
        active = tab == page
        hovered = tab_box.collidepoint(t._last_mouse)
        t._ui_target(tab_box, 'UI_ACTION:sheet:' + page)
        if active or hovered:
            pg.draw.rect(t.screen, SELECT if active else TIDE, tab_box, border_radius=4)
        pg.draw.rect(t.screen, GOLD if active else RULE, (tab_box.x, tab_box.bottom-3, tab_box.w, 2))
        n = min(tab_box.h - 10, tab_box.w // 4)
        t.screen.blit(icon(pg, page.lower(), n), (tab_box.x+6, tab_box.centery-n//2-2))
        text = pg.Rect(tab_box.x+n+11, tab_box.y, tab_box.w-n-15, tab_box.h-4)
        size = 16 if text.w >= 179 else 14
        lines = [title]
        if face(t, size, bold=True).size(title)[0] > text.w:
            lines = title.replace(' & ', ' &\n').split('\n') if '&' in title else title.split()
            size = 13
        for j, line in enumerate(lines):
            row = text.move(0, (2*j + 1 - len(lines))*8)
            label(t, line, row, GOLD if active else CREAM, size=size, bold=True, center=True)


def _metrics(t, box, tab, state, vit):
    metrics = [f'Health   {vit.hp}/{vit.max_hp}', f'Blood   {vit.blood}%', f'Pain   {vit.pain}%',
               f'Shock   {trauma.shock(vit, state.player_wounds)}%']
    if tab == 'Nutrition':
        mass = state.player_metabolism['lean_g'] + state.player_metabolism['fat_g']
        metrics = [f'Food   {100-vit.hunger}%', f'Water   {100-vit.thirst}%',
                   f'Stamina   {vit.stamina}%', f'Mass   {mass/1000:.1f} kg']
    for i, text in enumerate(metrics):
        row = t.pg.Rect(box.x + i * box.w // 4, box.y, box.w // 4, box.h)
        label(t, text, row, JADE, size=15 if box.w > 680 else 13, bold=True, center=True)


def _columns(t, area):
    left = t.pg.Rect(area.x, area.y, (area.w-12)//2, area.h)
    right = left.move(left.w+12, 0)
    for box in (left, right):
        tile(t, box)
    return left.inflate(-24,-16), right.inflate(-24,-16)


def _row(t, side, index):
    pitch = side.h // 10
    return t.pg.Rect(side.x, side.y + index*pitch, side.w, pitch)


def _bar(t, r, caption, value, limit=100, tone=JADE):
    label(t, caption, r.move(0,-4), size=14)
    score = face(t,14,bold=True).render(str(value),True,CREAM)
    t.screen.blit(score, score.get_rect(midright=(r.right,r.centery-4)))
    track = t.pg.Rect(r.x,r.bottom-6,r.w,4)
    t.pg.draw.rect(t.screen,RULE,track)
    track.w = int(track.w*max(0,min(1,value/limit)))
    t.pg.draw.rect(t.screen,tone,track)


def _nutrition(t, area, sim):
    state = sim.state
    m = state.player_metabolism
    totals = sim.nutrition.seven_day_totals(sim.clock.minute)
    left, right = _columns(t, area)
    label(t, 'Food balance', _row(t,left,0), GOLD, size=17, display=True)
    for i, group in enumerate(GROUPS,1):
        _bar(t, _row(t,left,i), group.title(), state.player_nutrition.get(group,0), tone=GOLD)
    label(t, 'Reserves', _row(t,left,6), GOLD, size=17, display=True)
    for i, group in enumerate(('vitamins','minerals','electrolytes'),7):
        _bar(t, _row(t,left,i), group.title(), m[group])
    label(t, 'Digestion', _row(t,right,0), GOLD, size=17, display=True)
    _bar(t, _row(t,right,1), f"Stomach · ml / {metabolism.STOMACH_ML}", m['stomach_ml'], metabolism.STOMACH_ML)
    values = [f"{m['energy']} kcal stored · {m['digest_calories']} digesting",
              f"Last hour · {m['last_burn']} kcal spent",
              f"Lean {m['lean_g']/1000:g} kg · Fat {m['fat_g']/1000:g} kg",
              f"Protein {m['protein']}g · Carbs {m['carbs']}g · Fat {m['fat']}g"]
    for i, text in enumerate(values,2):
        label(t, text, _row(t,right,i), size=14)
    label(t, 'Last seven days', _row(t,right,6), GOLD, size=17, display=True)
    label(t, f"{totals['meals']} servings · {totals['calories']:,} kcal", _row(t,right,7))
    for i, (one,two) in enumerate((('protein','carbs'),('fat','fiber')),8):
        label(t, f"{one.title()} {totals[one]} g    ·    {two.title()} {totals[two]} g", _row(t,right,i), size=14)


def _illness(t, sim, left, index):
    state = sim.state
    # Long modded symptom lists share the illness pager instead of running into controls.
    pages = []
    for uid in state.player_infections:
        case = state.infections.get(uid)
        if not case:
            continue
        disease = sim.registry.diseases.get(case.disease_id)
        name = disease.name if disease else case.disease_id
        lines = []
        if disease and case.stage == 'symptomatic':
            symptoms = ', '.join(disease.symptoms).capitalize()
            lines = t._wrap_pixel_text(symptoms, face(t,14), left.w)
        for start in range(0, max(1, len(lines)), 3):
            pages.append((case, name, lines[start:start+3]))
    label(t, 'Illness', _row(t,left,0), GOLD, size=17, display=True)
    immune = sum(end > sim.clock.minute for end in state.player_immunities.values())
    label(t, f'Active immunities   {immune}', _row(t,left,9), MUTED, size=14)
    if pages:
        index %= len(pages)
        case, name, symptoms = pages[index]
        label(t, name, _row(t,left,1), RUST, bold=True)
        label(t, f'{case.stage.title()}   ·   Severity {case.severity}', _row(t,left,2))
        hours = max(0, sim.clock.minute-case.exposed_minute) // 60
        label(t, f'Exposed {hours} h ago   ·   Load {case.viral_load}', _row(t,left,3), size=14)
        for i, line in enumerate(symptoms,4):
            label(t, line, _row(t,left,i), size=14)
        if case.treated or case.stage == 'symptomatic':
            care = 'Treated' if case.treated else 'Use an herbal tonic from Inventory.'
            label(t, care, _row(t,left,7), JADE, size=14)
        if len(pages) > 1:
            row = _row(t,left,8)
            t._button((row.x,row.centery-12,30,24),'<','UI_ACTION:prev')
            label(t, f'{index+1} / {len(pages)}', row, center=True)
            t._button((row.right-30,row.centery-12,30,24),'>','UI_ACTION:next')
    else:
        n = min(left.h//3, 118)
        t.screen.blit(icon(t.pg,'recovery',n), (left.centerx-n//2, left.centery-n//2-left.h//12))
        label(t, 'No active illness', _row(t,left,6), JADE, bold=True, center=True)


def _recovery(t, area, sim, vit, index):
    left, right = _columns(t, area)
    _illness(t, sim, left, index)
    rest = rest_conditions(sim)
    thermal = rest.thermal
    label(t, 'Rest & recovery', _row(t,right,0), GOLD, size=17, display=True)
    label(t, f'{rest.place.title()}   ·   Comfort {rest.comfort}', _row(t,right,1))
    shelter = 'Sheltered' if thermal.sheltered else 'Exposed'
    label(t, f'{shelter}   ·   {thermal.ambient}°C   ·   {vit.wetness}% wet', _row(t,right,2), size=14)
    trend = f'{thermal.drift:+d}/h' if thermal.drift else 'stable near 50'
    _bar(t, _row(t,right,3), 'Body heat   ·   '+trend, vit.body_temp)
    _bar(t, _row(t,right,4), 'Stamina', vit.stamina)
    status = 'Healing blocked' if rest.blockers else 'Ready to rest'
    label(t, status, _row(t,right,5), RUST if rest.blockers else JADE, bold=True)
    summary = rest.summary.removeprefix('Recovery blocked. ')
    line_y = _row(t,right,6).y
    lines = t._wrap_pixel_text(summary, face(t,14), right.w)
    pitch = min(22, (right.bottom-line_y)//max(1, len(lines)))
    for i, line in enumerate(lines):
        label(t, line, t.pg.Rect(right.x,line_y+i*pitch,right.w,pitch), size=14)
    if right.h >= 365:
        rate = metabolism.healing_percent(sim.state)
        label(t, f'Nutrition   ·   {rate}% wound healing rate', _row(t,right,9), JADE, size=14)


def draw_pages(t, sim, vit, tab, box, part, index, note):
    pg = t.pg
    targets = {}
    frame(pg, t.screen, box)
    inner = box.inflate(-26,-24)
    tabs = pg.Rect(inner.x, inner.y, inner.w, min(59, max(40,inner.h//10)))
    _tabs(t, tabs, tab)
    metrics = pg.Rect(inner.x, tabs.bottom, inner.w, min(40, max(27,inner.h//14)))
    _metrics(t, metrics, tab, sim.state, vit)
    hint_box = pg.Rect(inner.x, inner.bottom-23, inner.w, 23)
    area = pg.Rect(inner.x, metrics.bottom, inner.w, hint_box.y-metrics.bottom)
    if tab == 'Nutrition':
        area.h -= 36
        _nutrition(t, area, sim)
        t._button((area.centerx-90,area.bottom+5,180,30),'Meal history','UI_ACTION:history')
        hint = 'Food balance and reserves are scored out of 100.'
    elif tab == 'Recovery':
        _recovery(t, area, sim, vit, index)
        hint = 'Conditions for healing are checked again when you wake.'
    else:
        internal = tab == 'Internal'
        strip = pg.Rect(area.x,0,area.w,min(86,max(56,area.h//6)))
        strip.bottom = area.bottom
        area.h -= strip.h+7
        hover = draw_health(t, area, sim, internal, part, index, targets)
        detail(t, sim, strip, part, index, internal, targets)
        hint = health_status(sim,hover,internal) if hover else 'Select a body region to inspect it'
        hint += '   ·   Right-click a wound for care'
    label(t, note or hint, hint_box, GOLD if note else CREAM, center=True, size=14)
    return targets
