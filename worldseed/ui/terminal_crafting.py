"""Pageable keyboard routes for the same experiment and material quote as the workbench."""
from __future__ import annotations

from contextlib import contextmanager

from worldseed.systems.crafting_variants import TIERS
from worldseed.systems import arrows
from worldseed.ui.discovery import discovery_data, experiment_message, valid_samples
from worldseed.ui.material_choices import order_preference, terminal_material_detail, terminal_material_rows
from worldseed.ui.recipe_orders import explain_station, matches_recipe, terminal_order_rows
from worldseed.ui.session import RouteState
from worldseed.ui.widgets import prompt_text, select_menu, view_text


def terminal_browser(term, nav, sim, reg, inv, known, stations, order_detail, workshops=False):
    """Retain category/station and search results across order review and cancellation."""
    from worldseed.systems.workshops import WORKSHOP_PROFILES, recipes_for_station
    if workshops:
        groups = [(sid, WORKSHOP_PROFILES[sid].title) for sid in stations if sid in WORKSHOP_PROFILES]
        title = 'Workshops'
        empty = 'Move beside a usable workshop.'
    else:
        categories = sorted({r.category or 'general' for r in known})
        groups = [('search', 'Search learned recipes')] if known else []
        groups.extend((key, key.replace('_', ' ').title()) for key in categories)
        title = 'Recipes'
        empty = 'Use Discovery to try your first materials.'
    if not groups:
        view_text(term, empty, title=title)
        return None
    with _route(nav, 'groups', title) as group:
        while True:
            pick = select_menu(term, title, groups, state=group)
            if not pick:
                return None
            label, verb = dict(groups)[pick], 'Craft'
            if workshops:
                ids = {r.id for r in known}
                recipes = [r for r in recipes_for_station(reg, pick) if r.id in ids]
                verb = WORKSHOP_PROFILES[pick].action_label
            elif pick == 'search':
                query = prompt_text(term, 'Search', 'Name, material or station', max_len=48)
                if query is None:
                    continue
                recipes = [r for r in known if matches_recipe(reg, r, query)]
            else:
                recipes = [r for r in known if (r.category or 'general') == pick]
            with _route(nav, 'techniques', label) as listing:
                if not recipes:
                    view_text(term, 'No matching learned techniques.', title=label, state=listing)
                    continue
                rows = []
                station_notes = {}
                for recipe in recipes:
                    pref = order_preference(sim.crafting, recipe, inv, 'auto')
                    missing = sim.crafting.missing_requirements(recipe.id, inv, set(stations), preference=pref)
                    missing = explain_station(sim, recipe, missing, station_notes)
                    result = ', '.join(f'{reg.items[arrows.product(i,pref)].name} ×{n}' for i,n in recipe.outputs.items())
                    name=("Resume "+recipe.name if recipe.id in inv.projects else recipe.name)
                    rows.append((recipe.id, f"{name} → {result} · {missing[0] if missing else 'Ready'}"))
                while True:
                    rid = select_menu(term, label, rows, state=listing)
                    if not rid:
                        break
                    outcome = order_detail(reg.recipes[rid], verb)
                    if outcome is not None:
                        return outcome


@contextmanager
def _route(nav, key, title):
    state = nav.push(RouteState(key, title))
    try:
        yield state
    finally:
        nav.back()


def terminal_order(term, nav, recipe, verb, inv, registry, quote):
    """Choose a quantity, compare usable stock and explicitly accept the full cost."""
    one = quote(1)
    if one['missing']:
        with _route(nav, 'shortage', recipe.name) as state:
            view_text(term, '\n'.join(one['missing']), title=recipe.name, state=state)
        return None
    if one.get("project"):
        with _route(nav,"order",recipe.name) as order:
            if select_menu(term,recipe.name,[("resume","Resume work")],state=order,subtitle=one["description"]):
                return one["batches"],one["material_preference"]
        return None
    options = one.get('material_choices', ())
    if any(row['key'] in TIERS for row in options):
        with _route(nav, 'materials', 'Materials') as material:
            while True:
                pref = select_menu(term, 'Choose material', terminal_material_rows(one), state=material)
                if not pref:
                    return None
                selected = next(row for row in options if row['key'] == pref)
                result = _quantity(term, nav, recipe, verb, inv, registry, quote, one, selected)
                if result:
                    return result
    return _quantity(term, nav, recipe, verb, inv, registry, quote, one)


def _quantity(term, nav, recipe, verb, inv, registry, quote, one, selected=None):
    rows = terminal_order_rows(recipe, one, inv, registry, verb, choice=selected)
    info = f"{one['skill_name']} level {one['skill_level']} · {one['description']}"
    with _route(nav, 'order', recipe.name) as order:
        while True:
            result = select_menu(term, recipe.name, rows, state=order, subtitle=info)
            if not result or not result.isdigit():
                return None
            count = int(result)
            data = quote(count)
            choices = ([(selected['key'], selected['label'])] if selected
                       else terminal_material_rows(data) or [('auto', 'Auto')])
            with _route(nav, 'materials', 'Materials') as material:
                while True:
                    pref = choices[0][0] if len(choices) == 1 else select_menu(
                        term, 'Choose materials', choices, state=material)
                    if not pref:
                        break
                    if data.get('material_choices'):
                        lines = terminal_material_detail(data, pref)
                    else:
                        lines = [f"Spend {item['name']} ×{item['qty']}" for item in data['consumed_items']]
                        lines += [f"Retain {item['name']} ×{item['need']}" for item in data['inputs'] if item.get('retained')]
                        lines += [f"Retain {name} tool · quality {have}/{need}" for name, have, need in data['tools']]
                        lines += [f"Make {item['name']} ×{item['qty']}" for item in data['outputs']]
                    with _route(nav, 'review', 'Confirm order') as review:
                        action = f"{verb} ×{count} · {data['minutes']} min"
                        if select_menu(term, recipe.name, [('make', action)], state=review,
                                       subtitle='\n'.join(lines), presentation='order_review') == 'make':
                            return count, pref
                    if len(choices) == 1:
                        break


def terminal_experiment(term, nav, sim, reg, inv, nearby, submit, order_detail):
    """No implicit mix on slot five. Inspect, remove, try or follow a known technique."""
    samples, station, feedback = [], '', ''
    with _route(nav, 'experiments', 'Experiment') as tray:
        while True:
            samples = valid_samples(samples, inv)
            data = discovery_data(sim, reg, inv, samples, nearby(), station)
            station = data['discovery_station']
            tabs = data['discovery_stations']
            index = next(i for i, item in enumerate(tabs) if item['id'] == station)
            actions = []
            latest = data.get('latest_result')
            if latest:
                actions.append(('view', f"View recipe · {latest['name']}"))
            if data['state'] == 'ready':
                actions.append(('mix', 'Try this mix · spends samples on success'))
            if len(tabs) > 1:
                actions.append(('station', 'Change site · ' + tabs[(index + 1) % len(tabs)]['name']))
            for i, iid in enumerate(samples):
                actions.append((f'remove:{i}', f'Remove {i+1} · {reg.items[iid].name}'))
            if samples:
                actions.append(('clear', 'Clear samples'))
            for iid, item in data['items'].items():
                n = samples.count(iid)
                actions.append((iid, f"{item['name']} · {item['count']-n} free · {n} staged"))
            if not actions:
                view_text(term, 'Pick up a loose stone or gather a plant.', title=tray.title)
                return
            title = f"{tabs[index]['name']} · {len(samples)}/5"
            pick = select_menu(term, title, actions, state=tray, subtitle=feedback or experiment_message(data))
            feedback = ''
            if not pick:
                return
            if pick == 'view':
                feedback = order_detail(reg.recipes[latest['id']], 'Craft') or ''
            elif pick == 'station':
                station = tabs[(index + 1) % len(tabs)]['id']
            elif pick == 'clear':
                samples.clear()
            elif pick.startswith('remove:'):
                samples.pop(int(pick.split(':')[1]))
            elif pick == 'mix':
                rid, clue, outcome = submit(tuple(samples), station)
                if rid or clue:
                    samples.clear()
                if rid:
                    outputs = reg.recipes[rid].outputs
                    count = 1+len(sim.state.player_crafting_log[-1].get('also_learned',()))
                    feedback = f'Prototype \u00d7{len(outputs)} received   /   {count} learned'
                else:
                    feedback = clue or outcome
                tray.selected = 0
            elif pick in data['items']:
                item = data['items'][pick]
                with _route(nav, 'sample', item['name']) as detail:
                    choices = []
                    if item['can_stage'] and len(samples) < 5 and samples.count(pick) < item['count']:
                        choices.append(('add', 'Stage one sample'))
                    choices.append(('notes', 'Properties and clues'))
                    choices.extend(zip(item['learned_ids'], item['known_recipes']))
                    while True:
                        action = select_menu(term, item['name'], choices, state=detail)
                        if not action:
                            break
                        if action == 'add':
                            samples.append(pick)
                            break
                        if action == 'notes':
                            notes = [' · '.join(tag.replace('_',' ') for tag in item['tags'])]
                            notes += ['Try the ' + hint['station_name'] for hint in data['known_hints']
                                      if hint['item_id'] == pick]
                            with _route(nav, 'notes', item['name']) as state:
                                view_text(term, '\n'.join(notes), title=item['name'], state=state)
                        elif action in item['learned_ids']:
                            feedback = order_detail(reg.recipes[action], 'Craft') or ''
                            if feedback:
                                break
