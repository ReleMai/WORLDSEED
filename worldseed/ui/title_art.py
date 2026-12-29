"""Wall-clock title landscape and the graphical skin for startup MenuRows."""
from __future__ import annotations

from math import cos, sin

from worldseed.config import ENGINE_VERSION, PACKAGE_ROOT
from worldseed.systems.appearance import APPEARANCE_COLORS, APPEARANCE_CHOICES
from worldseed.ui.layout import title_viewport
from worldseed.systems import night_start, workshop_start
from worldseed.ui.new_world import CHOICES, FIELDS, MODES, POOLS

ASSETS = PACKAGE_ROOT / 'assets'
INK, GOLD, IVORY = (6, 25, 29), (243, 198, 113), (253, 243, 215)
MUTED, LINE, JADE = (177, 203, 195), (65, 91, 88), (26, 66, 66)


class TitleArt:
    def __init__(self, term):
        self.term = term
        self.pg = pg = term.pg
        from worldseed.ui.landscapes import Landscape
        self.land = Landscape(pg)
        self.logo = pg.image.load(str(ASSETS / 'worldseed.png'))
        self.backdrop = None
        self.last_frame = 0
        self.fonts = {}
        self.character = None
        self._mode_plates = {}

    def n(self, value):
        return round(value * self.scale)

    def box(self, x, y, w, h):
        return self.pg.Rect(self.x + self.n(x), self.y + self.n(y), self.n(w), self.n(h))

    def font(self, size, serif=False):
        key = max(1, self.n(size)), serif
        if key not in self.fonts:
            path = ASSETS / ('title.ttf' if serif else 'body.ttf')
            self.fonts[key] = self.pg.font.Font(str(path), key[0])
        return self.fonts[key]

    def text(self, label, point, size, color=IVORY, *, serif=False, align='midleft', limit=0):
        font = self.font(size, serif)
        if limit:
            label = self.term._fit_ui_text(label, font, limit)
        image = font.render(label, True, color)
        self.screen.blit(image, image.get_rect(**{align: point}))

    def block(self, label, x, y, width, *, size=20, color=MUTED, lines=6):
        pos = self.box(x, y, width, 0)
        for part in label.splitlines():
            for line in self.term._wrap_pixel_text(part, self.font(size), pos.w):
                if not lines:
                    return
                self.text(line, pos.topleft, size, color)
                pos.y += self.n(size + 4)
                lines -= 1

    def _scene(self):
        pg = self.pg
        w, h = self.screen.get_size()
        self.scale, self.x, self.y = title_viewport(w, h)
        if self.backdrop is None or self.backdrop.get_size() != (w, h):
            self.fonts.clear()
            self.backdrop = pg.Surface((w, h), pg.SRCALPHA)
            shadow = pg.Surface((w, 1), pg.SRCALPHA)
            for x in range(w):
                fade = min(1., max(0., (0.56 - x / w) * 3))
                shadow.set_at((x, 0), (*INK, round(fade * 133)))
            self.backdrop.blit(pg.transform.scale(shadow, (w, h)), (0, 0))
            self.badge = pg.transform.smoothscale(self.logo, (self.n(70), self.n(70)))
            # Soft light sprites are sized once per viewport.
            glow = pg.Surface((80, 80), pg.SRCALPHA)
            for r in range(39, 0, -1):
                pg.draw.circle(glow, (255, 219, 133, int(230 * (1 - r/40)**3)), (40, 40), r)
            self.mote = pg.transform.smoothscale(glow, (self.n(32), self.n(32)))
            self.haze = pg.transform.smoothscale(glow, (w // 2, h // 3))
        self.last_frame = pg.time.get_ticks()
        self.land.paint(self.screen, self.land.phase(self.last_frame, self.term._reduced_motion))
        self.screen.blit(self.backdrop, (0, 0))

    def _home(self, rows, selected, now):
        pg, screen = self.pg, self.screen
        w, h = screen.get_size()
        t = now / 1000
        cx = int(min(.228 * w, self.n(346) + w * .02))
        if not self.term._reduced_motion:
            for i in range(3):
                self.haze.set_alpha(60 + int(25 * sin(t * .6 + i)))
                pt = (int(w * (.43 + .135*i + .05*cos(.26*t+i))), int(h*(.45 + .035*sin(i+t*.13))))
                screen.blit(self.haze, self.haze.get_rect(center=pt))
            for i in range(52):
                u = (i * .7821 + t * (.015 + .004 * (i % 4))) % 1
                px = int(w * ((i * .618 + .018 * sin(t*.7 + i) + .05*u) % 1))
                py = int(h * (1.03 - .64 * u))
                light = sin(u*3.14159) * (.65 + .35*cos(i + t*1.75))
                self.mote.set_alpha(int(235 * light))
                screen.blit(self.mote, self.mote.get_rect(center=(px, py)))
                if light > .32:
                    pg.draw.circle(screen, GOLD, (px, py), max(1, self.n(2*light)))
        mid = self.y + self.n(78)
        for sign in (-1, 1):
            pg.draw.line(screen, GOLD, (cx+sign*self.n(48), mid), (cx+sign*self.n(144), mid))
            self.diamond(cx+sign*self.n(148), mid, 4, GOLD)
        screen.blit(self.badge, self.badge.get_rect(center=(cx, mid)))
        title_y = self.y + self.n(156)
        for offset, color in [(3, (4, 14, 20)), (1, (165, 118, 63)), (0, IVORY)]:
            self.text('WORLDSEED', (cx, title_y+self.n(offset)), 62, color, serif=True, align='center')
        step = self.n(54 if len(rows) > 4 else 62)
        for index, row in enumerate(rows):
            y = self.y + self.n(245) + step * index
            rect = pg.Rect(0, 0, self.n(328), self.n(48))
            rect.center = cx, y
            active = selected == index
            if active:
                shapes = [rect.midleft, (rect.left+self.n(22), rect.top), (rect.right-self.n(22), rect.top),
                          rect.midright, (rect.right-self.n(22), rect.bottom), (rect.left+self.n(22), rect.bottom)]
                pg.draw.polygon(screen, JADE, shapes)
                pg.draw.polygon(screen, GOLD, shapes, 1)
                for sign in (-1, 1):
                    self.diamond(cx+sign*self.n(137), y, 5, GOLD)
            self.text(row.label, (cx, y+2), 23, (2, 15, 20), align='center', serif=True)
            self.text(row.label, (cx, y), 23, GOLD if active else IVORY, align='center', serif=True)
            self.term._ui_target(rect, f'UI_SELECT:{index}')
        if rows[selected].hint:
            self.text(rows[selected].hint, (cx, self.y+self.n(572)), 18, IVORY,
                      align='center', limit=self.n(370))
        self.text(ENGINE_VERSION, (self.n(22), h-self.n(20)), 15, MUTED)

    def diamond(self, x, y, radius, color):
        r = max(1, self.n(radius))
        self.pg.draw.polygon(self.screen, color, [(x-r,y),(x,y-r),(x+r,y),(x,y+r)])

    def button(self, rect, label, token, primary=False):
        hot = rect.collidepoint(self.term._last_mouse)
        fill = IVORY if hot and primary else GOLD if primary else JADE if hot else INK
        self.pg.draw.rect(self.screen, fill, rect, border_radius=4)
        self.pg.draw.rect(self.screen, GOLD if hot or primary else LINE, rect, 1, border_radius=4)
        self.text(label, rect.center, 18, INK if primary else IVORY, align='center', limit=rect.w-4)
        self.term._ui_target(rect, token)

    def _row(self, menu, row, i, index, active, rect):
        page, key = menu.page, row.key
        value = menu.values[index]
        editing = key == menu.edit
        cycling = (page == 'options' or page in ('attributes','skills') or
                   (page in ('world','survivor','training') and key in CHOICES))
        color = JADE if active else (16, 43, 46)
        pg = self.pg
        pg.draw.rect(self.screen, color, rect, border_radius=4)
        if active:
            pg.draw.rect(self.screen, GOLD, rect, 1, border_radius=4)
        self.term._ui_target(rect, f'UI_SELECT:{i}')
        left, right = rect.left + self.n(16), rect.right - self.n(16)
        self.text(row.label, (left, rect.centery), 20, IVORY, limit=self.n(210 if page!='load' else 360))
        if cycling:
            for delta, x in ((-1, rect.right-self.n(245)), (1, rect.right-self.n(43))):
                self.button(pg.Rect(x, rect.top+self.n(5), self.n(36), rect.height-self.n(10)),
                            ('<' if delta < 0 else '>') if page not in POOLS else ('-' if delta < 0 else '+'),
                            f'UI_ACTION:adjust:{index}:{delta}')
            cx = rect.right-self.n(126)
            self.text(value, (cx, rect.centery), 19, GOLD, align='center', limit=self.n(155))
        elif editing:
            value = getattr(menu.draft, key) + '|'
            while len(value)>1 and self.font(19).size(value)[0] > self.n(330):
                value = value[1:]
            if menu.replace:
                area = pg.Rect(0,0,self.font(19).size(value)[0],self.n(25))
                area.midright = right, rect.centery
                pg.draw.rect(self.screen, (90, 113, 88), area)
            self.text(value, (right,rect.centery), 19, IVORY, align='midright')
        else:
            self.text(value, (right, rect.centery), 19, GOLD, align='midright',
                      limit=self.n(120 if page=='load' else 313))
        if page == 'survivor' and key in APPEARANCE_CHOICES and key != 'hair':
            for j, shade in enumerate(APPEARANCE_CHOICES[key]):
                pos = left+self.n(120+j*19), rect.centery
                radius = max(1, self.n(8))
                if shade == menu.draft.choice(key):
                    pg.draw.circle(self.screen, IVORY, pos, radius+2)
                pg.draw.circle(self.screen, APPEARANCE_COLORS[shade], pos, radius)
                target = pg.Rect(0,0,2*radius+2,rect.h)
                target.center = pos
                self.term._ui_target(target, f'UI_ACTION:adjust:{index}:{shade}')

    def _mode_cards(self, menu):
        """The workshop card previews the seed's trade, including after a reroll."""
        pg = self.pg
        # Keep the subject of each widescreen painting within a portrait crop.
        scenes = {'bandit': ('bandit', .5), 'wilderness': ('03.jpg', .73), 'village': ('04.jpg', .91), night_start.ORIGIN: ('07.jpg', .85), 'capital': ('05.jpg', .5)}
        trade = workshop_start.trade_for(menu.draft.seed.encode())
        scenes[workshop_start.ORIGIN] = {
            'Carpenter': ('16.jpg', .8), 'Fisherman': ('19.jpg', .81),
            'Blacksmith': ('06.jpg', .75), 'Alchemist': ('27.jpg', .82),
            'Farmer': ('17.jpg', .8),
        }[trade.name]
        rect = self.box(38,349,86,150)
        if self._mode_plates and next(iter(self._mode_plates.values())).get_size()!=rect.size:
            self._mode_plates.clear()
        for i, (key, label) in enumerate(MODES.items()):
            rect = self.box(38+i*92,349,86,150)
            name, focus = scenes[key]
            if name not in self._mode_plates:
                path = next((p for p in self.land.paths if p.name == name), None)
                try:
                    source = pg.image.load(str(path or ASSETS / 'title_landscape.jpg'))
                except (OSError, pg.error):
                    path = None
                    source = pg.image.load(str(ASSETS / 'title_landscape.jpg'))
                if path is None:
                    focus = (.03, .49, .97, .30, .64, .45)[i]
                w, h = source.get_size()
                crop = rect.fit(source.get_rect())
                crop.x = round((w - crop.w) * focus)
                art = pg.transform.smoothscale(source.subsurface(crop), rect.size)
                if path is None and key == night_start.ORIGIN:
                    art = pg.transform.grayscale(art)
                    art.fill((85, 140, 203), special_flags=pg.BLEND_RGB_MULT)
                if key == 'bandit':
                    from worldseed.systems.outlaws import ROOT
                    captain = pg.image.load(str(ROOT/'outlaws'/'bandit_15.png'))
                    figure = captain.subsurface(captain.get_bounding_rect())
                    frame = figure.get_rect().fit(pg.Rect(0,0,rect.width,round(rect.height*.74)))
                    art.blit(pg.transform.scale(figure,frame.size),frame.topleft)
                fade = pg.Surface((1,rect.height),pg.SRCALPHA)
                for line in range(rect.height):
                    opacity = max(0,min(240,round((line/rect.height-.43)*558)))
                    fade.set_at((0,line),(*INK,opacity))
                art.blit(pg.transform.scale(fade,rect.size),(0,0))
                self._mode_plates[name] = art
            active = key == menu.draft.origin
            hot = rect.collidepoint(self.term._last_mouse)
            self.screen.blit(self._mode_plates[name],rect)
            tone = GOLD if active else IVORY if hot else LINE
            pg.draw.rect(self.screen,tone,rect,max(1,self.n(3 if active else 1)))
            if active:
                self.diamond(rect.centerx,rect.bottom-self.n(46),6,GOLD)
            labels = ('Naked and', 'Afraid') if key == night_start.ORIGIN else (label,)
            if key == 'bandit': labels = ('A Bandits','Life')
            for j, line in enumerate(labels):
                baseline = 23 + (len(labels)-1)*8 - j*16
                self.text(line,(rect.centerx,rect.bottom-self.n(baseline)),15,GOLD if active else IVORY,
                          align='center',limit=rect.width-self.n(6))
            self.term._ui_target(rect, f'UI_ACTION:adjust:2:{key}')

    def _details(self, menu, row):
        page, d = menu.page, menu.draft
        if page in ('survivor', 'review', 'training'):
            from worldseed.presentation.character_models import character_surface
            night = d.origin == night_start.ORIGIN
            dressed = d.origin == workshop_start.ORIGIN and page != 'survivor'
            key = d.sex, tuple(d.appearance.items()), self.scale, page, night, dressed
            if not self.character or self.character[0] != key:
                gear = workshop_start.GEAR if dressed else None
                sprite = character_surface(self.pg, d.sex, d.appearance, gear, base_layer=night)
                height = self.n(304 if page=='survivor' else 192)
                width = round(sprite.get_width() * height / sprite.get_height())
                self.character = key, self.pg.transform.scale(sprite, (width, height))
            sprite = self.character[1]
            center = self.box(787, 284 if page=='survivor' else 222, 0, 0).topleft
            radius = max(1, round(sprite.get_height()*.55))
            self.pg.draw.circle(self.screen, (22, 57, 58), center, radius)
            self.pg.draw.circle(self.screen, LINE, center, radius, 1)
            self.screen.blit(sprite, sprite.get_rect(center=center))
            if page == 'survivor':
                self.text(d.player, self.box(787,493,0,0).topleft, 26, GOLD,
                          align='center', serif=True, limit=self.n(330))
                self.text('You start without gear.' if night else 'Equipped gear appears in play.', self.box(787,533,0,0).topleft,
                          18, MUTED, align='center')
                return
            y = 367
        else:
            y = 166
        if page in POOLS:
            self.text(f'{d.left(page)} points left', self.box(620, y, 0,0).topleft, 22, GOLD)
            y += 60
        self.text(row.label, self.box(620,y,0,0).topleft, 24, GOLD, serif=True, limit=self.n(345))
        hint = row.hint or ('Use the wheel or Page Up and Page Down for more controls.' if page == 'help' else '')
        self.block(hint, 620, y+44, 340, size=18, lines=7)
        if page == 'world':
            self._mode_cards(menu)
            night = d.origin == night_start.ORIGIN
            heading = 'Your first night' if night else 'Your first day'
            if d.origin == workshop_start.ORIGIN:
                trade = workshop_start.trade_for(d.seed.encode())
                heading = trade.name + '’s workshop'
            self.text(heading, self.box(620,355,0,0).topleft,
                      24, GOLD, serif=True)
            if night:
                opening = ('You wake alone in the woods at 22:00, bruised and without gear. '
                           'Find cover and evade the monsters until sunrise.')
            elif d.origin == 'bandit':
                opening = 'Start with a hooked blade, leather armor and a place at the fire. Speak to the captain. Avoid the watch.'
            elif d.origin == 'capital':
                opening = 'Follow the paved streets to the market. Ask a caravan leader what they have brought from the villages.'
            elif d.origin == 'wilderness':
                opening = 'You arrive empty-handed. Forage for food and look for water and natural shelter.'
            elif d.origin == workshop_start.ORIGIN:
                station = trade.fixture.replace('_', ' ')
                opening = (f'Start with a {station}, bed, chest, gear, tools and {workshop_start.COPPER} copper. '
                           'You know trade recipes and most locals. The guilds trust you.')
            else:
                opening = 'You arrive empty-handed. Meet the locals and check the village board for work.'
            self.block(opening, 620, 398, 340, size=19, color=IVORY)

    def _panel(self, menu, rows, selected, start, total):
        from worldseed.ui.title_screen import STEPS, NEXT
        pg, page = self.pg, menu.page
        rect = self.box(0, 0, 1000, 622)
        panel = pg.Surface(rect.size, pg.SRCALPHA)
        panel.fill((5, 24, 29, 239))
        self.screen.blit(panel, rect)
        pg.draw.rect(self.screen, LINE, rect, 1)
        self.text(menu.nav.current.title, self.box(38, 63, 0, 0).topleft, 35, IVORY, serif=True)
        if page in STEPS or page in POOLS:
            current = 'training' if page in POOLS else page
            for j, label in enumerate(('World', 'Survivor', 'Training', 'Review')):
                color = GOLD if STEPS[j] == current else MUTED
                x = 460 + j*134
                self.text(f'0{j+1}  {label}', self.box(x,63,0,0).topleft, 17, color)
                if j < STEPS.index(current) or (page in POOLS and current == STEPS[j]):
                    self.term._ui_target(self.box(x-6,41,121,47), 'UI_ACTION:step:'+STEPS[j])
                if STEPS[j] == current:
                    pg.draw.rect(self.screen, GOLD, self.box(x,85,105,2))
        pg.draw.line(self.screen, LINE, self.box(38,107,0,0).topleft, self.box(960,107,0,0).topleft)
        step = min(66, 389 // len(rows)) if total <= 8 else 48
        for i, row in enumerate(rows):
            self._row(menu,row,i,i+start,i==selected,self.box(38,130+i*step,546,step-5))
        self._details(menu, rows[selected])
        if total > 8:
            self.button(self.box(625,509,50,40), '<', 'PGUP')
            self.button(self.box(885,509,50,40), '>', 'PGDN')
            self.text(f'Page {start//8+1} / {(total+7)//8}', self.box(780,529,0,0).topleft, 18, align='center')
        self.button(self.box(38,551,114,43),'Back', 'ESC')
        if page in ('world','training','survivor'):
            label = {'world':'Roll seed', 'training':'Random build', 'survivor':'Random look'}[page]
            self.button(self.box(166,551,166,43), label, 'UI_ACTION:roll')
        if page in NEXT:
            self.button(self.box(368,551,216,43), NEXT[page]+'   ›', 'UI_ACTION:next', True)
        hint = 'Enter to accept   ·   Esc to undo' if menu.edit else (
            'Select a field to edit   ·   Tab to continue' if page=='world' else
            'Tab to continue   ·   Esc to go back' if page in STEPS else
            'Select to add or remove a talent' if page=='talents' else
            'Use the arrows to move points' if page in POOLS else
            'Changes are saved automatically' if page=='options' else '')
        self.text(menu.message or hint, self.box(40,529,0,0).topleft, 17,
                  GOLD if menu.message else MUTED, limit=self.n(540))

    def draw(self, menu, rows, selected, start, total):
        self.screen = self.term.screen
        self.term._pointer_targets.clear()
        self._scene()
        if menu.page == 'home':
            self._home(rows, selected, self.last_frame)
        else:
            self._panel(menu, rows, selected, start, total)
        self.pg.display.flip()


    def loading(self, subtitle, phase, detail, progress):
        self.screen = self.term.screen
        self._scene()
        panel = self.box(75, 358, 850, 240)
        bg = self.pg.Surface(panel.size, self.pg.SRCALPHA)
        bg.fill((*INK, 239))
        self.screen.blit(bg, panel)
        self.pg.draw.rect(self.screen, LINE, panel, 1)
        center = self.box(147, 425, 0, 0).topleft
        self.screen.blit(self.badge, self.badge.get_rect(center=center))
        self.text(subtitle, self.box(210,402,0,0).topleft, 24, GOLD, serif=True)
        self.text(phase, self.box(210,445,0,0).topleft, 26, IVORY, limit=self.n(588))
        self.text(f'{int(progress*100)}%', self.box(884,444,0,0).topleft, 22, GOLD, align='midright')
        bar = self.box(115, 492, 770, 7)
        self.pg.draw.rect(self.screen, LINE, bar)
        bar.width = round(bar.width * progress)
        self.pg.draw.rect(self.screen, GOLD, bar)
        self.diamond(bar.right, bar.centery, 8, GOLD)
        self.block(detail, 115, 533, 770, size=19, lines=3)
        self.pg.display.flip()
