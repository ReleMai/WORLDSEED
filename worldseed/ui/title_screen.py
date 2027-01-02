"""Graphical startup controller using the shared widgets, input pump and route stack."""
from __future__ import annotations

import secrets

from worldseed.systems.appearance import APPEARANCE_CHOICES
from worldseed.ui import startup
from worldseed.ui.creation_names import suggestion
from worldseed.systems import night_start, workshop_start
from worldseed.ui.new_world import CHOICES, FIELDS, MODES, POOLS, Draft
from worldseed.ui.session import NavigationStack, RouteState
from worldseed.ui.startup_options import change_option, option_rows
from worldseed.ui.widgets import MenuRow, select_menu

STEPS = ('world', 'survivor', 'training', 'review')
TITLES = {'world': 'New world', 'survivor': 'Appearance', 'training': 'Training',
          'review': 'Final review', 'load': 'Load game', 'options': 'Options',
          'help': 'Controls', **{key: key.title() for key in POOLS}}
NEXT = {'world': 'Appearance', 'survivor': 'Training', 'training': 'Review',
        'review': 'Begin journey', 'options': 'Done', **{key: 'Done' for key in POOLS}}


class TitleScreen:
    def __init__(self, term, saves):
        from worldseed.ui.title_art import TitleArt
        self.term = term
        self.saves = saves
        self.latest = next((s for s in saves if s.resumable), None)
        self.nav = NavigationStack(RouteState('home', 'Worldseed'))
        self.draft = None
        self.art = TitleArt(term)
        self.edit = self.pending = None
        self.message = ''
        self.frame = None
        self.size = term.size

    @property
    def page(self):
        return self.nav.current.route_id

    def rows(self):
        page, d = self.page, self.draft
        if page == 'home':
            if self.latest:
                s = self.latest
                yield MenuRow('continue', 'Continue', f'{s.world_name}  ·  {s.player_name}  ·  Day {s.day}'), ''
            yield MenuRow('world', 'New game'), ''
            if self.saves:
                yield MenuRow('load', 'Load game'), ''
            yield MenuRow('options', 'Options'), ''
            yield MenuRow('help', 'Controls'), ''
            yield MenuRow('quit', 'Quit'), ''
        elif page == 'load':
            for i, s in enumerate(self.saves):
                hint = f'{s.player_name}  ·  Day {s.day}\n{s.saved_label}\n{s.path.name}' if s.valid else s.error
                status = f'Day {s.day}' if s.checkpoint else 'Seed only'
                yield MenuRow(str(i), s.world_name, hint), status if s.valid else 'Unavailable'
        elif page == 'options':
            yield from option_rows(self.term)
        elif page == 'help':
            from worldseed.ui.gpu_hud import keybinding_rows
            for i, (label, binding) in enumerate(keybinding_rows()):
                yield MenuRow(str(i), label), binding
        elif page == 'world':
            yield MenuRow('world', 'World name', 'Give this world a name. Existing worlds with the same name are kept.'), d.world
            yield MenuRow('seed', 'Map seed', 'Reuse the same seed to recreate this geography, or roll a new one.'), d.seed
            yield MenuRow('origin', 'Scenario'), MODES[d.origin]
            if d.origin == workshop_start.ORIGIN:
                yield MenuRow('profession', 'Profession'), d.profession
        elif page == 'survivor':
            yield MenuRow('player', 'Character name', 'Choose your name.'), d.player
            for key, label in [('sex', 'Body'), ('skin', 'Skin tone'), ('hair', 'Hairstyle'),
                               ('hair_color', 'Hair colour'), ('eyes', 'Eye colour'), ('tunic', 'Cloth dye'),
                               ('facial_hair', 'Facial hair'), ('scar', 'Scar')]:
                if key != 'tunic' or d.origin != night_start.ORIGIN:
                    yield MenuRow(key, label), d.choice(key).replace('_',' ').title()
        elif page == 'training':
            strengths = ', '.join(key.title() for key, value in sorted(d.build['skills'].items(), key=lambda pair: -pair[1])[:3] if value)
            hint = f'{strengths or "No trained skills"}\nChanging builds replaces your point choices. Every build can be edited.'
            yield MenuRow('preset', 'Starting build', hint), d.preset
            for key, (_, budget, _, _) in POOLS.items():
                yield MenuRow(key, key.title(), d.summary(key)), f'{budget - d.left(key)} / {budget} points'
        elif page in POOLS:
            for key, label, *costs, hint in POOLS[page][0]:
                values = d.build[page]
                if page == 'talents':
                    cost = costs[0]
                    value = ('Selected' if key in values else 'Add') + f'  ·  {cost} pt'
                else:
                    value = str(values[key])
                yield MenuRow(key, label, hint), value
        elif page == 'review':
            mode = MODES[d.origin]
            if d.origin == workshop_start.ORIGIN:
                mode += '  ·  ' + d.profession
            yield MenuRow('world', 'World', f'{d.world}\n{mode}\nSeed  {d.seed}'), mode
            yield MenuRow('survivor', 'Survivor', d.player), d.player
            for key in POOLS:
                yield MenuRow('training', key.title(), d.summary(key)), 'Review'

    def menu_page_size(self, presentation=''):
        return 9 if self.page in ('survivor','options') else 8

    def present_feature_menu(self, presentation, title, rows, selected, *, page_start, total, **kwargs):
        self.nav.current.selected = page_start + selected
        self.frame = rows, selected, page_start, total
        self.nav.current.scroll = page_start
        self.art.draw(self, *self.frame)

    def animate(self, now):
        if getattr(self.term,"_local_sound",None):
            from time import monotonic
            self.term._local_sound.score.update(self.term._local_sound,"harbor",monotonic())
        if (self.frame and self.page in ('home', 'world') and not self.term._reduced_motion
                and getattr(self.term, '_focused', True) and now - self.art.last_frame >= 45):
            self.art.draw(self, *self.frame)

    def read_key(self):
        key = self.term.read_key()
        if key == '\t' and self.page in NEXT:
            return 'UI_ACTION:next'
        if key in ('LEFT', 'RIGHT'):
            rows, selected, start, _ = self.frame
            if self.page in ('load', 'help'):
                return 'PGUP' if key == 'LEFT' else 'PGDN'
            if self.page in ('world','survivor') and rows[selected].key in FIELDS:
                return 'UI_ACTION:roll' if rows[selected].key == 'seed' else 'UI_ACTION:name'
            if self.page in POOLS or self.page == 'options' or (
                    self.page in STEPS[:-1] and rows[selected].key in CHOICES):
                return 'UI_ACTION:adjust:' + str(start + selected) + (':-1' if key == 'LEFT' else ':1')
            return 'UI_REDRAW'
        return key

    def _type(self, key):
        d = self.draft
        original = getattr(d, key)
        self.edit = key
        self.term._set_input_mode('text')
        try:
            self.replace = True
            while True:
                self.art.draw(self, *self.frame)
                token = self.term.read_key()
                if token == 'ESC':
                    setattr(d, key, original)
                    return None
                if token in ('\r', '\n', '\t') or token.startswith(('UI_SELECT:', 'UI_ACTION:')):
                    setattr(d, key, getattr(d, key).strip() or original)
                    return token if token.startswith('UI_') else None
                value = '' if self.replace else getattr(d, key)
                if token == '\b':
                    setattr(d, key, value[:-1])
                elif len(token) == 1 and token.isprintable():
                    setattr(d, key, (value + token)[:FIELDS[key]])
                elif token in ('RIGHT', 'END'):
                    pass
                else:
                    continue
                self.replace = False
        finally:
            self.edit = None
            self.term._set_input_mode('ui')

    def _push(self, page):
        self.nav.push(RouteState(page, TITLES[page]))

    def _advance(self):
        if self.page not in STEPS:
            self.nav.back()
        elif self.page == 'training' and any(self.draft.left(pool) for pool in POOLS):
            self.message = 'Spend the remaining points to continue.'
        elif self.page == 'review':
            return self.draft.selection()
        else:
            self._push(STEPS[STEPS.index(self.page) + 1])

    def _choose(self, choice, rows):
        page, d = self.page, self.draft
        direction, exact = 1, None
        if choice is None:
            self.nav.back()
            return
        if choice.startswith('UI_ACTION:step:'):
            target = choice.split(':')[-1]
            while self.nav.can_go_back and self.page != target:
                self.nav.back()
            return
        if choice == 'UI_ACTION:clear' and page == 'training':
            d.preset = 'Custom'
            d.build = {key: [] if key == 'talents' else {row[0]: minimum for row in defs}
                       for key,(defs,_,minimum,_) in POOLS.items()}
            self.message = 'Choose a pool to spend points.'
            return
        if choice == 'UI_ACTION:next':
            return self._advance()
        if choice == 'UI_ACTION:name':
            field = 'world' if page == 'world' else 'player'
            setattr(d, field, suggestion(field, getattr(d, field)))
            return
        if choice == 'UI_ACTION:roll':
            if page == 'world':
                d.seed = secrets.token_hex(8)
            elif page == 'survivor':
                d.appearance.update({key: secrets.choice(options) for key, options in APPEARANCE_CHOICES.items()})
            elif page == 'training':
                d.preset, d.build = 'Random', startup._random_build()
            return
        if choice.startswith('UI_ACTION:adjust:'):
            _, _, index, delta = choice.split(':')
            self.nav.current.selected = int(index)
            choice = rows[int(index)].key
            if delta in ('1', '-1'):
                direction = int(delta)
            else:
                exact = delta
        if page == 'home':
            if choice == 'continue':
                return startup.StartSelection(self.latest.path, False)
            if choice == 'world' and self.draft is None:
                self.draft = Draft()
            self._push(choice)
        elif page == 'load':
            save = self.saves[int(choice)]
            if save.valid:
                return startup.StartSelection(save.path, False)
            self.message = 'This save could not be opened.'
        elif page == 'options':
            self.message = change_option(self.term, choice, direction)
        elif page == 'review':
            while self.nav.can_go_back and self.page != choice:
                self.nav.back()
        elif page in POOLS:
            self.message = d.adjust(page, choice, direction)
        elif page in STEPS:
            if choice in CHOICES:
                d.cycle(choice, direction, exact)
            elif choice in POOLS:
                self._push(choice)

    def run(self):
        term = self.term
        term._title_screen = self
        if getattr(term,'_local_sound',None):
            from time import monotonic
            term._local_sound.score.update(term._local_sound, 'harbor', monotonic())
        term._set_input_mode('ui')
        term._current_presentation = 'title'
        term._ui_context = term._menu_header_base = None
        term._hover_context = term._interior_context = None
        term._hud_tooltips.clear()
        term._menu_ambient_rects = ()
        term._static_atlas_view = False
        if hasattr(term, '_snapshot'):
            term._snapshot = term._last_world = None
        term.pg.mouse.set_visible(True)
        try:
            while True:
                items = list(self.rows())
                rows = [row for row, _ in items]
                self.values = [value for _, value in items]
                if self.pending:
                    choice, self.pending = self.pending, None
                    self.frame = rows, self.nav.current.selected, 0, len(rows)
                else:
                    choice = select_menu(self, self.nav.current.title, rows, presentation='title',
                                         state=self.nav.current, allow_escape=self.nav.can_go_back)
                if self.page in ('world', 'survivor') and choice in FIELDS:
                    follow = self._type(choice)
                    if follow and follow.startswith('UI_SELECT:'):
                        index = int(follow.split(':')[1])
                        self.nav.current.selected = index
                        follow = rows[index].key if choice != rows[index].key else None
                    self.pending = follow
                    continue
                self.message = ''
                if choice == 'quit':
                    return None
                selection = self._choose(choice, rows)
                if selection is not None:
                    return selection
        finally:
            term._title_screen = None
            term._pointer_targets.clear()
            term._current_presentation = ''
