"""Wall-clock title landscape and the graphical skin for startup MenuRows."""
from __future__ import annotations

from math import cos, sin

from worldseed.config import ENGINE_VERSION, PACKAGE_ROOT
from worldseed.systems.appearance import APPEARANCE_COLORS, APPEARANCE_CHOICES
from worldseed.ui.layout import title_viewport
from worldseed.systems import night_start, workshop_start
from worldseed.ui.new_world import CHOICES, POOLS
from .fieldbook import frame
from .title_theme import GOLD, INK, IVORY, JADE, LINE, MUTED, button_frame

ASSETS = PACKAGE_ROOT / 'assets'


class TitleArt:
    def __init__(self, term):
        self.term = term
        self.pg = pg = term.pg
        from .title_parallax import TitleParallax
        self.land = TitleParallax(pg)
        self.logo = pg.image.load(str(ASSETS / 'worldseed.png'))
        self.backdrop = None
        self.last_frame = 0
        self.fonts = {}
        self.character = None

    def n(self, value):
        return round(value * self.scale)

    def box(self, x, y, w, h):
        return self.pg.Rect(self.x + self.n(x), self.y + self.n(y), self.n(w), self.n(h))

    def font(self, size, serif=False):
        key = max(1, self.n(size)), serif
        if key not in self.fonts:
            path = ASSETS / ('gatehouse/Gatehouse.ttf' if serif else 'body.ttf')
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

    def _scene(self, page):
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
        self.land.paint(self.screen, self.last_frame, harbor=page != "home", still=self.term._reduced_motion)
        self.screen.blit(self.backdrop, (0, 0))

    def _home(self, rows, selected, now):
        pg, screen = self.pg, self.screen
        w, h = screen.get_size()
        t = now / 1000
        cx = max(self.n(205),min(round(w*.18),self.n(325)))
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
        step = self.n(49 if len(rows) > 4 else 58)
        panel = pg.Rect(0, 0, self.n(346), step*len(rows)+self.n(54))
        panel.midtop = cx,self.y+self.n(208)
        frame(self.term,panel)
        for index,row in enumerate(rows):
            active = selected == index
            rect = pg.Rect(panel.x+self.n(24),panel.y+self.n(22)+index*step+(self.n(16) if index else 0),
                           panel.w-self.n(48),step-self.n(5)+(self.n(16) if not index else 0))
            if active or not index:
                button_frame(pg,screen,rect,active=active,ornaments=active)
            elif index>1:
                pg.draw.line(screen,LINE,(rect.x+self.n(36),rect.y-2),(rect.right-self.n(36),rect.y-2))
            y=rect.centery
            if row.hint:
                y-=self.n(10)
                self.text(row.hint,(cx,y+self.n(24)),15,IVORY,align='center',limit=rect.w-self.n(36))
            self.text(row.label,(cx,y),19,GOLD if active else IVORY,align='center',serif=True)
            self.term._ui_target(rect,f'UI_SELECT:{index}')
        self.text(ENGINE_VERSION, (self.n(22), h-self.n(20)), 15, MUTED)

    def diamond(self, x, y, radius, color):
        r = max(1, self.n(radius))
        self.pg.draw.polygon(self.screen, color, [(x-r,y),(x,y-r),(x+r,y),(x,y+r)])

    def button(self, rect, label, token, primary=False):
        hot = rect.collidepoint(self.term._last_mouse)
        small = rect.width <= self.n(54)
        pad = button_frame(self.pg,self.screen,rect,active=hot or primary,
                           ornaments=primary, outline=IVORY if hot else None)
        self.text(label, rect.center, 18, GOLD if primary or hot else IVORY, align='center',
                  serif=not small, limit=rect.width-2*pad)
        self.term._ui_target(rect, token)

    def _row(self, menu, row, i, index, active, rect):
        page, key = menu.page, row.key
        value = menu.values[index]
        editing = key == menu.edit
        cycling = (page == 'options' or page in ('attributes','skills') or
                   (page in ('world','survivor','training') and key in CHOICES))
        pg = self.pg
        pad = self.n(12)
        if active:
            pg.draw.rect(self.screen,JADE,rect)
            pg.draw.rect(self.screen,GOLD,(rect.x,rect.y,self.n(3),rect.h))
        pg.draw.line(self.screen,LINE,rect.bottomleft,rect.bottomright)
        if page=='load':
            from .gpu_hud import _icon
            _icon(self.term,'journal',pg.Rect(rect.x+pad,rect.y,rect.h,rect.h))
            pad+=rect.h
        self.term._ui_target(rect, f'UI_SELECT:{i}')
        left, right = rect.left + pad, rect.right - pad
        label_limit = self.n(210 if page!='load' else 315)
        self.text(row.label, (left,rect.centery), 20, GOLD if active else IVORY, limit=label_limit)
        available = right - left - min(label_limit, self.font(20).size(row.label)[0]) - self.n(14)
        if cycling:
            extra = 64 if page == 'options' else 0
            for delta, x in ((-1, rect.right-self.n(245+extra)), (1, rect.right-self.n(55))):
                self.button(pg.Rect(x, rect.top+self.n(5), self.n(36), rect.height-self.n(10)),
                            ('<' if delta < 0 else '>') if page not in POOLS else ('-' if delta < 0 else '+'),
                            f'UI_ACTION:adjust:{index}:{delta}')
            cx = rect.right-self.n(132+extra//2)
            self.text(value, (cx, rect.centery), 18, GOLD, align='center', limit=self.n(150+extra))
        elif editing:
            value = getattr(menu.draft, key) + '|'
            while len(value)>1 and self.font(19).size(value)[0] > available:
                value = value[1:]
            if menu.replace:
                area = pg.Rect(0,0,self.font(19).size(value)[0],self.n(25))
                area.midright = right, rect.centery
                pg.draw.rect(self.screen, (90, 113, 88), area)
            self.text(value, (right,rect.centery), 19, IVORY, align='midright')
        else:
            self.text(value, (right, rect.centery), 19, GOLD, align='midright',
                      limit=available)
        if page == 'survivor' and key in ('skin','hair_color','tunic','eyes'):
            for j, shade in enumerate(APPEARANCE_CHOICES[key]):
                pos = left+self.n(118+j*18), rect.centery
                radius = max(1, self.n(8))
                if shade == menu.draft.choice(key):
                    pg.draw.circle(self.screen, IVORY, pos, radius+2)
                pg.draw.circle(self.screen, APPEARANCE_COLORS[shade], pos, radius)
                target = pg.Rect(0,0,2*radius+2,rect.h)
                target.center = pos
                self.term._ui_target(target, f'UI_ACTION:adjust:{index}:{shade}')

    def _details(self, menu, row):
        page, d = menu.page, menu.draft
        if page=='load':
            self._saved_world(row)
            return
        if page=='training':
            self._training(menu,row)
            return
        if page in ('survivor', 'review'):
            from worldseed.presentation.character_models import character_surface
            night = d.origin == night_start.ORIGIN
            key = d.sex, tuple(d.appearance.items()), self.scale, page, d.origin
            if not self.character or self.character[0] != key:
                from worldseed.systems.appearance import starting_gear
                gear = starting_gear(d.origin)
                sprite = character_surface(self.pg, d.sex, d.appearance, gear, base_layer=night)
                height = self.n(304 if page=='survivor' else 192)
                width = round(sprite.get_width() * height / sprite.get_height())
                self.character = key, self.pg.transform.scale(sprite, (width, height))
            sprite = self.character[1]
            center = self.box(787, 284 if page=='survivor' else 222, 0, 0).topleft
            radius = max(1, round(sprite.get_height()*.55))
            self.pg.draw.circle(self.screen, (45,65,45), center, radius)
            self.pg.draw.circle(self.screen, LINE, center, radius, 1)
            self.screen.blit(sprite, sprite.get_rect(center=center))
            if page == 'survivor':
                self.text(d.player, self.box(787,493,0,0).topleft, 26, GOLD,
                          align='center', serif=True, limit=self.n(330))
                clothes = d.appearance.get('clothes','tunic').replace('_',' ').title()
                self.text('You start without gear.' if night else clothes, self.box(787,533,0,0).topleft,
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

    def _saved_world(self, row):
        # Use the title landscape. Selecting a checkpoint must never open its world.
        rect = self.box(612,132,350,175)
        self.land.paint(self.screen.subsurface(rect), 0, harbor=True, still=True)
        self.pg.draw.rect(self.screen,LINE,rect,1)
        self.text(row.label,self.box(615,338,0,0).topleft,24,GOLD,serif=True,limit=rect.w)
        self.block(row.hint,615,371,341,size=17,lines=5)
        self.button(self.box(615,544,341,47),'Load selected game','\r',True)

    def _training(self, menu, row):
        d=menu.draft
        rect=self.box(615,129,346,370)
        self.pg.draw.rect(self.screen,(234,208,156),rect)
        self.pg.draw.rect(self.screen,(158,115,65),rect.inflate(-14,-14),1)
        self.text(d.preset,self.box(787,180,0,0).topleft,25,(72,44,23),serif=True,align='center')
        self.text('Starting skills',self.box(645,228,0,0).topleft,17,(130,58,32))
        for i,(k,n) in enumerate(sorted(((k,n) for k,n in d.build['skills'].items() if n),key=lambda kv:-kv[1])[:5]):
            y=266+i*43
            self.text(k.replace('_',' ').title(),self.box(645,y,0,0).topleft,17,INK,limit=self.n(144))
            for j in range(10):
                self.diamond(*self.box(794+j*11,y,0,0).topleft,4,(48,83,50) if j<n else (186,151,96))
            self.text(str(n),self.box(925,y,0,0).topleft,18,INK,align='center')
        self.text("Choose any of "+str(len(d.build['skills']))+" skills",self.box(38,425,0,0).topleft,20,GOLD,serif=True)
        self.block("Start from a profession or clear the board. Spend your points across trades, fighting styles and lore.",38,448,540,size=17,lines=3)
        self.button(self.box(616,551,190,43),'Clear points','UI_ACTION:clear')
        self.text('Unspent  '+str(sum(d.left(k) for k in POOLS)), self.box(825,571,0,0).topleft,17,GOLD)


    def _panel(self, menu, rows, selected, start, total):
        from worldseed.ui.title_screen import STEPS, NEXT
        pg, page = self.pg, menu.page
        rect = self.box(0, 0, 1000, 622)
        veil = pg.Surface(self.screen.get_size(),pg.SRCALPHA)
        veil.fill((7,21,16,134))
        self.screen.blit(veil,(0,0))
        if page in STEPS or page in POOLS:
            from .gatehouse import border
            border(pg, self.screen, rect, 'map' if page == 'world' else 'folk')
        else:
            frame(self.term,rect,106)
        self.text(menu.nav.current.title, self.box(56, 63, 0, 0).topleft, 35, IVORY, serif=True)
        if page in STEPS or page in POOLS:
            current = 'training' if page in POOLS else page
            for j, label in enumerate(('World', 'Appearance', 'Training', 'Review')):
                color = GOLD if STEPS[j] == current else MUTED
                x = 427 + j*134
                self.text(f'0{j+1}  {label}', self.box(x,63,0,0).topleft, 17, color)
                if j < STEPS.index(current) or (page in POOLS and current == STEPS[j]):
                    self.term._ui_target(self.box(x-6,41,121,47), 'UI_ACTION:step:'+STEPS[j])
                if STEPS[j] == current:
                    pg.draw.rect(self.screen, GOLD, self.box(x,85,105,2))
        pg.draw.line(self.screen, LINE, self.box(38,107,0,0).topleft, self.box(960,107,0,0).topleft)
        page_size = menu.menu_page_size()
        if page == 'world':
            from .scenario_art import world
            world(self,menu,rows,selected)
        else:
            step = min(66, 386 // min(total,page_size))
            for i, row in enumerate(rows):
                name = page == 'survivor' and row.key == 'player'
                self._row(menu,row,i,i+start,i==selected,self.box(38,130+i*step,442 if name else 546,step-5))
                if name:
                    self.button(self.box(486,130,98,step-5),'Roll','UI_ACTION:name')
            self._details(menu, rows[selected])
        if total > page_size:
            self.button(self.box(625,509,50,40), '<', 'PGUP')
            self.button(self.box(885,509,50,40), '>', 'PGDN')
            self.text(f'Page {start//page_size+1} / {(total+page_size-1)//page_size}', self.box(780,529,0,0).topleft, 18, align='center')
        self.button(self.box(38,551,114,43),'Back', 'ESC')
        if page in ('training','survivor'):
            label = 'Random build' if page=='training' else 'Random look'
            self.button(self.box(163,551,186,43), label, 'UI_ACTION:roll')
        if page in NEXT:
            self.button(self.box(299 if page=='world' else 359,551,223,43), NEXT[page], 'UI_ACTION:next', True)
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
        self._scene(menu.page)
        if menu.page == 'home':
            self._home(rows, selected, self.last_frame)
        else:
            self._panel(menu, rows, selected, start, total)
        self.pg.display.flip()
