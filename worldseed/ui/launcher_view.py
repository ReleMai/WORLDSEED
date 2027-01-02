"""The standalone launcher's artwork, layout and update log."""
from __future__ import annotations

from functools import lru_cache

import pygame as pg

from worldseed.config import PACKAGE_ROOT
from worldseed.ui.widgets import MenuRow

ART = PACKAGE_ROOT / 'assets'
SIZE = (1120, 700)
GOLD = (237, 196, 124)
CREAM = (255, 242, 209)
INK = (12, 28, 31)
MUTED = (166, 193, 191)
RULE = (64, 85, 84)
ROWS = (
    MenuRow('play', 'Play'),
    MenuRow('continue', 'Continue'),
    MenuRow('previous', 'Previous entry'),
    MenuRow('next', 'Next entry'),
    MenuRow('update', 'Check for updates'),
)
NOTES = (
    ('1.2.1   /   A steady hand',
     'Tap Bellows or E and watch your stamina. Keep the crucible in the green band for six seconds. Toggle the vent with Q to protect purity.'),
    ('1.2.1   /   Casting iron',
     'Drag sideways to aim and down to tip. Release to stop. A full mold sets in 12 game minutes. Look for Iron Ingot in your pack.'),
    ('1.2.1   /   Heat and repair',
     'Use the hooded forge to heat ingots or damaged gear. Carry hot metal to the anvil with tongs. Broken pieces need matching replacement stock.'),
    ('1.2.1   /   Keep your place',
     'Open inventory, equip tools and change the time speed while working. Visible HUD controls stay active over workshop menus.'),
    ('1.2.1   /   Pack light',
     'Strength increases your limit and a heavy load slows you. Endurance saves stamina. New smiths keep spare supplies in the workshop chest.'),
    ('1.2.1   /   Room to grow',
     'Settlements on recent layouts can build along existing streets again. Larger towns keep working at surviving bakeries.'),
    ('1.2.0   /   Fire & Clay',
     'Follow the smoke. A burning charcoal pile casts a small glow. The smelter, furnace and kiln light the workshop while they work.'),
    ('1.2.0   /   From ore to edge',
     'Start as a Blacksmith. Mix ore, fuel and scrap, work the bellows, then carry the crucible to the mold with both hands on the tongs.'),
    ('1.2.0   /   At the anvil',
     'Choose from 81 patterns. Strike hot metal, reheat cold spots and quench to finish. Skilled smiths can earn a talent for naming their work.'),
    ('1.2.0   /   A steady wheel',
     'Start as a Potter. Drag to shape the clay and use Q and E to follow the green speed band. Lifting your hand lets the wheel keep turning.'),
    ('1.2.0   /   Six places in the kiln',
     'Fire six pieces on separate timers. Leave them to cool while you work. A return visit may bring a fine pot, a lasting impression or a handful of shards.'),
    ('1.2.0   /   Fuel for the forge',
     'Mine coal or cover a stack of wood. Return with a shovel after six hours. Better fuel improves the heat, and the Coal Man supplies local smithies.'),
    ('1.2.0   /   Night watch',
     'Lamps, flames and passing torches extend your sight. Listen for a watchman, check the town map and keep an eye on the road after dark.'),
    ('1.2.0   /   A working town',
     'Visit staffed markets, farms and taverns. Find work, follow freight from a mine to the harbor, or step aboard a ship and meet its crew.'),
    ('1.2.0   /   Out in the field',
     'Try the Fieldbook and sliding hotbar. Compare individual gear, see its material finish on your traveler and watch tools move with each stroke.'),
    ('1.1.0   /   Shadows & Steel',
     'Pick locks, ambush a caravan or slip past the mayor’s guard. Witnesses can shout for help, flee or join a fight.'),
    ('1.1.0   /   Word on the road',
     'Study entire notices, decipher unfamiliar numbers and listen to nearby voices. Check your pack for stolen goods before you face the watch.'),
    ('1.0.0   /   The first morning',
     'Choose a trade, roll a name and dress for the road. Watch the world take shape, then meet your traveler as the camera pulls back.'),
    ('1.0.0   /   Make yourself at home',
     'Adjust screen mode, resolution and interface size in Options. Windows installations now check for signed updates on launch.'),
    ('Dev 96   /   Wanted',
     'Read a warrant, follow a sighting and bring a prisoner to the watch. Witnesses can identify you, and a stolen coat may give you away.'),
    ('Dev 95   /   A bandit’s life',
     'Join a road company, visit the fence or explore a stockade. Try the new travel tools and listen for sounds along the road.'),
    ('Dev 94   /   Constellations',
     'Follow four paths for each skill and spend points on talents that suit your travels, your craft or your next fight.'),
    ('Dev 93   /   Notices in the square',
     'Find work on a village board, read an illustrated book and track your progress in the journal.'),
    ('Dev 92   /   Words in the wild',
     'Practice a language, turn the pages of the skills book and look for new wildlife on your travels.'),
    ('Dev 89–91   /   Tales by the fire',
     'Read and converse with the people you meet. Check where a blow landed and decide what to do when a rival falls.'),
    ('Dev 85–88   /   A crowded house',
     'Explore busy interiors, manage companions, inspect your equipment and find a place to call home.'),
    ('Dev 84   /   Open doors',
     'Walk into furnished homes, step through a courtyard gate and plant a village field. Check your gear, examine an injury or browse the new pack grid.'),
    ('Dev 82   /   Merchants at the gates',
     'Explore denser towns with new street plans, watchtowers and guarded gateways. Ask a caravan leader about the road, then trade from the wagons.'),
    ('Dev 81   /   The city gates',
     'Choose Capital to begin beside a walled city. Follow a village wagon, trade with its leader and see which guilds shape the market.'),
    ('Dev 79   /   The first night',
     'Start injured and empty-handed in Naked and Afraid. Watch villagers at work, outfit your traveler and discover thirty new landscapes.'),
    ('Dev 78   /   The village journal',
     'Learn a trade, read the town board and pin a story to your map. Watch for curious eyes at the market. The world keeps moving while you browse.'),
    ('Dev 77   /   Village life',
     'Follow the farmers to their pens, read notices in the square and meet the neighbors. Look for new homes, moving characters and a redesigned field journal.'),
    ('Dev 76   /   A new beginning',
     'Build your character with a live preview, see equipment on your traveler and explore farther through softer layers of mist.'),
    ('Dev 75   /   Three roads, three markets',
     'Pick up work from village boards, trade with local workshops and track new prey. Take care on the roads after nightfall.'),
    ('Dev 74   /   A living village',
     'Follow a worker through the day, compare household supplies and hear the change in weather as you travel.'),
)


@lru_cache(maxsize=24)
def font(size, serif=False, bold=False):
    face = pg.font.Font(str(ART / ('title.ttf' if serif else 'body.ttf')), size)
    face.set_bold(bold)
    return face


def label(surface, text, xy, size, color, *, center=False, serif=False, bold=False, width=None):
    face = font(size, serif, bold)
    text = ' '.join(str(text).split())
    if width and face.size(text)[0] > width:
        text = text[:width]
        while text and face.size(text + '…')[0] > width:
            text = text[:-1]
        text += '…'
    ink = face.render(text, True, color)
    box = ink.get_rect(center=xy) if center else ink.get_rect(midleft=xy)
    surface.blit(ink, box)


def page_notes(notes):
    """Keep the full text available even for long release notes."""
    pages = []
    face = font(19)
    for title, body in notes:
        lines, line = [], ''
        for word in body.split():
            if face.size(line + ' ' + word)[0] > 638 and line:
                lines.append(line)
                line = ''
            while face.size(word)[0] > 638:
                split = min(len(word), 80)
                while face.size(word[:split])[0] > 638:
                    split -= 1
                lines.append(word[:split])
                word = word[split:]
            line = (line + ' ' + word).strip()
        lines.append(line)
        pages.extend((title, lines[i:i + 3]) for i in range(0, len(lines), 3))
    return pages


def cut_frame(surface, rect, color, stroke=0, corner=8):
    x, y, w, h = rect
    c = corner
    pg.draw.polygon(surface, color, [(x+c, y), (x+w-c, y), (x+w, y+c), (x+w, y+h-c),
                                    (x+w-c, y+h), (x+c, y+h), (x, y+h-c), (x, y+c)], stroke)


def diamond(surface, center, r, color):
    x, y = center
    pg.draw.polygon(surface, color, [(x, y-r), (x+r, y), (x, y+r), (x-r, y)])


class LauncherView:
    def __init__(self):
        from worldseed.ui.landscapes import Landscape
        self.gallery = Landscape(pg, start=1)
        self.base = pg.Surface(SIZE, pg.SRCALPHA)
        self.canvas = pg.Surface(SIZE)
        self.rects = {
            'play': pg.Rect(96, 256, 322, 62),
            'continue': pg.Rect(96, 332, 322, 74),
            'previous': pg.Rect(612, 515, 38, 34),
            'next': pg.Rect(658, 515, 38, 34),
            'update': pg.Rect(761, 609, 306, 52)}
        self._paint_base()

    def _paint_base(self):
        panel = self.base
        shade = pg.Surface((1120, 490), pg.SRCALPHA)
        for x in range(700):
            a = round(145 * min(1, (700-x)/350))
            pg.draw.line(shade, (2, 16, 22, a), (x, 0), (x, 490))
        panel.blit(shade, (0, 0))
        pg.draw.rect(panel, (12, 27, 30), (0, 490, 1120, 210))
        pg.draw.line(panel, GOLD, (0, 490), (1119, 490))
        pg.draw.line(panel, RULE, (727, 520), (727, 666))
        icon = pg.image.load(str(ART / 'worldseed.png'))
        panel.blit(pg.transform.smoothscale(icon, (90, 90)), (212, 46))
        for direction in (-1, 1):
            pg.draw.line(panel, GOLD, (257+direction*54, 91), (257+direction*132, 91))
            diamond(panel, (257+direction*134, 91), 4, GOLD)
        label(panel, 'WORLDSEED', (259, 183), 66, (5, 14, 17), center=True, serif=True, bold=True)
        label(panel, 'WORLDSEED', (257, 180), 66, CREAM, center=True, serif=True, bold=True)
        for direction in (-1, 1):
            pg.draw.line(panel, (184, 149, 87), (257+direction*12, 225), (257+direction*121, 225))
        diamond(panel, (257, 225), 5, GOLD)
        label(panel, 'UPDATE LOG', (48, 533), 17, GOLD, bold=True)
        label(panel, 'INSTALLED BUILD', (761, 533), 17, GOLD, bold=True)

    def render(self, state, phase=None):
        canvas = self.canvas
        self.gallery.paint(canvas.subsurface((0, 0, 1120, 490)), phase or self.gallery.phase(pg.time.get_ticks()))
        canvas.blit(self.base, (0, 0))
        title, lines = state.pages[state.page]
        label(canvas, title, (48, 578), 28, CREAM, serif=True, width=645)
        for i, line in enumerate(lines):
            label(canvas, line, (49, 616 + 24*i), 19, (204, 220, 215))
        label(canvas, f'{state.page+1}   /   {len(state.pages)}', (555, 533), 17, MUTED, center=True)
        label(canvas, state.build, (761, 566), 20, CREAM)
        label(canvas, state.status, (761, 589), 16, state.status_color, width=313)
        for row in ROWS:
            rect = self.rects[row.key]
            hot = state.focus == row.key
            enabled = state.enabled(row.key)
            gold = row.key == 'play' and enabled
            if gold:
                fill = (255, 221, 153) if hot else (231, 184, 103)
                border, text = CREAM, INK
            else:
                fill = (36, 64, 65) if hot and enabled else INK
                border = GOLD if hot and enabled else ((134, 145, 125) if enabled else RULE)
                text = CREAM if enabled else (126, 148, 148)
            cut_frame(canvas, rect, fill)
            cut_frame(canvas, rect, border, 2 if hot and enabled else 1)
            x, y = rect.center
            if gold:
                cut_frame(canvas, rect.inflate(-10, -10), (164, 107, 48), 1, 5)
                pg.draw.polygon(canvas, INK, [(x-55, y-8), (x-55, y+8), (x-43, y)])
                label(canvas, row.label, (x+10, y), 28, INK, center=True, serif=True, bold=True)
            elif row.key == 'continue':
                label(canvas, row.label, (x, y-12), 24, text, center=True, serif=True)
                save = state.save
                info = f'{save.world_name}  /  {save.player_name}  /  Day {save.day}' if save else 'No saved world yet'
                label(canvas, info, (x, y+15), 16, MUTED, center=True, width=292)
            elif row.key in ('previous', 'next'):
                sign = -1 if row.key == 'previous' else 1
                pg.draw.lines(canvas, text, False, [(x-3*sign, y-6), (x+3*sign, y), (x-3*sign, y+6)], 2)
            else:
                label(canvas, state.update_label if row.key == 'update' else ('Starting…' if state.child else 'Play'),
                      (x, y), 19, text, center=True, bold=True)
        if state.error:
            pg.draw.rect(canvas, INK, (18, 424, 486, 42), border_radius=6)
            label(canvas, state.error, (261, 445), 17, (255, 197, 161), center=True, width=470)
        return canvas
