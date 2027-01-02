"""Transient receipts for items the player actually put in their pack."""
from worldseed.core.events import ItemMark
from worldseed.sim.commands import (
    ComponentCraftCommand, CraftCommand, DiscoveryPotCommand, FishingCommand, GatherCommand,
    FrontierCommand, HarvestCommand, PickupCommand, ProcessCarcassCommand,
    StealContainerCommand, TakeFromContainerCommand, TacticalCommand,
)
from .gear_text import RARITY
from .field_style import CREAM, GOLD, diamond, face
from .layout import pickup_area

ENTER_MS = 210
HOLD_MS = 2400
EXIT_MS = 390
LIFETIME = ENTER_MS + HOLD_MS + EXIT_MS
DETAIL_MS = 2000
MAX_ROWS = 24
BONUS = (156, 231, 185)


def _heading(command):
    if type(command).__name__ == 'DropCommand':
        return 'DROPPED'
    if type(command).__name__ in ('ConverseCommand','BuyCommand','SellCommand','CaravanTradeCommand','HarborTradeCommand'):
        return 'TRADE'
    if isinstance(command, (CraftCommand, ComponentCraftCommand, DiscoveryPotCommand)):
        return 'CRAFTED'
    if isinstance(command, (TakeFromContainerCommand, StealContainerCommand, FrontierCommand)):
        return 'LOOTED'
    if isinstance(command, TacticalCommand):
        return 'RECOVERED' if command.verb == 'extract' else 'BODY LOOT'
    if isinstance(command, ProcessCarcassCommand):
        return 'RECOVERED'
    if isinstance(command, FishingCommand):
        return command.method.upper() + ' FISHING'
    if isinstance(command, PickupCommand):
        return 'PICKED UP'
    if isinstance(command, HarvestCommand):
        return 'HARVESTED'
    return 'GATHERED'


class PickupNotice:
    """Combine quick successive pickups, paging large floor piles three at a time."""

    def __init__(self):
        self.rows = {}
        self.source = None
        self.started = self.redraw_at = None
        self.card = self.key = None
        self.page_size = 3
        self.duration = LIFETIME
        self.entering = True

    def _advance(self, now):
        if self.started is not None and now - self.started >= self.duration:
            for key in list(self.rows)[:self.page_size]:
                del self.rows[key]
            self.started = None
            self.entering = True

    def add(self, command, received, now):
        self._advance(now)
        # A new ground interaction replaces a displayed receipt. Still collect
        # all the stacks in one pile and undisplayed transfers in a loot menu.
        source = ((type(command), received[0].position) if received and
                  isinstance(command, (PickupCommand, GatherCommand, HarvestCommand)) else None)
        if self.rows and (self.started is not None or source != self.source):
            self.rows.clear()
            self.started = None
            self.entering = True
        self.source = source
        heading = _heading(command)
        self.heading = heading if not self.rows or heading == self.heading else 'COLLECTED'
        for event in received:
            # Distinct finishes and rolls in a single inventory stack stay separate.
            key = event.item_id, event.mark or event.weight_g
            if key not in self.rows and len(self.rows) >= MAX_ROWS:
                del self.rows[next(iter(self.rows))]
            self.rows[key] = self.rows.get(key, 0) + event.amount
        # The next world frame may be minutes away if a transfer menu is still open.
        if self.started is not None:
            self.entering = False
        self.started = None
        self.redraw_at = now

    def frame(self, owner, registry, now):
        # Do not spend the first reading interval behind a menu or a work timer.
        if owner._input_mode != 'world' or getattr(getattr(owner, '_live_panels', None), 'refreshing', False):
            return
        self._advance(now)
        if not self.rows:
            owner._pickups = None
            return
        area = owner.pg.Rect(pickup_area(*owner.screen.get_size()))
        if area.w < 112 or area.h < 55:
            self.redraw_at = None
            return
        if self.started is None:
            self.started = now
        age = now - self.started
        rows = tuple(self.rows.items())[:3]
        key = self.heading, rows, area.size
        if key != self.key:
            self.card, self.page_size = _paint(owner, registry, self.heading, rows, area)
            detailed = any(isinstance(mark, ItemMark) and mark.traits
                           for (_, mark), _ in rows[:self.page_size])
            duration = LIFETIME + (DETAIL_MS if detailed else 0)
            # A resize can change which rows fit. Keep the current reading time.
            self.duration = max(self.duration, duration) if age else duration
            self.key = key
        box = self.card.get_rect(bottomleft=area.bottomleft)
        alpha = 1.
        if not owner._reduced_motion:
            entrance = age / ENTER_MS if self.entering else 1.
            progress = min(1., entrance, (self.duration - age) / EXIT_MS)
            alpha = progress * progress * (3 - 2 * progress)
            box.y += round(9 * (1 - alpha))
        if owner._reduced_motion:
            self.redraw_at = self.started + self.duration
        elif alpha == 1.:
            self.redraw_at = self.started + self.duration - EXIT_MS + 1
        else:
            self.redraw_at = now + 50
        return self.card, box, alpha


def _bonus_lines(traits, font, width):
    from .gear_text import trait_name
    """Keep a percentage and its stat together when wrapping a narrow card."""
    lines = []
    for stat, amount in traits:
        label = trait_name(stat)
        bonus = f'{amount:+d}% {label}'
        if lines and font.size(lines[-1] + '  ·  ' + bonus)[0] <= width:
            lines[-1] += '  ·  ' + bonus
        else:
            lines.append(bonus)
    return lines


def _row(owner, registry, iid, detail, count, width, edge):
    pg = owner.pg
    mark = detail if isinstance(detail, ItemMark) else None
    item = registry.items.get(iid)
    name = item.name if item else iid.split(':')[-1].replace('_', ' ').title()
    if mark:
        name = mark.name.strip() or name
    elif detail and count == 1:
        name += f' · {detail/1000:.2f} kg'

    # Gear gets a small tier line above its full title and its rolled attributes below.
    size = max(13, min(19 if mark else 22, edge//2))
    title = face(owner, size)
    small = face(owner, max(11, min(15, size-3)))
    color = RARITY.get(mark.rarity, CREAM) if mark else CREAM
    gain = face(owner, min(16, size) if mark else size, bold=True).render(f'{count:+d}', True, GOLD if count>0 else (255,120,101))
    icon_size = edge + (edge//3 if mark else 0)
    x = 16 + icon_size
    lines = []
    if mark and mark.rarity:
        tier = small.render(mark.rarity.upper(), True, color)
        lines.append((tier, x + gain.get_width() + 8))
    else:
        x += gain.get_width() + 6
    room = max(1, width-x)
    if mark:
        names = owner._wrap_pixel_text(name, title, room)
        if len(names) > 1 and names[-2].endswith(' of') and title.size('of ' + names[-1])[0] <= room:
            names[-2] = names[-2][:-3]
            names[-1] = 'of ' + names[-1]
        lines.extend((title.render(line, True, color), x) for line in names)
        for line in _bonus_lines(mark.traits, small, room):
            lines.append((small.render(line, True, BONUS), x))
    else:
        label = owner._fit_ui_text(name, title, room)
        lines.append((title.render(label, True, color), x))
    text_height = sum(ink.get_height() for ink, _ in lines)
    height = max(icon_size, text_height + 10)
    right = max(left + ink.get_width() for ink, left in lines)
    row = pg.Surface((min(width, right + 4), height), pg.SRCALPHA)
    if mark:
        icon = owner._panel_item_sprite(iid, pg.Rect(0, 0, icon_size, icon_size), mark.material)
    else:
        path = owner._visuals.resolve(owner._visuals.ref('items', iid))
        icon = owner._load_sprite(path, edge-3, edge-3)
    if icon:
        row.blit(icon, icon.get_rect(center=(13+icon_size//2, height//2)))
    y = (height-text_height)//2
    row.blit(gain, gain.get_rect(midleft=(16+icon_size, y + lines[0][0].get_height()//2)))
    for ink, left in lines:
        row.blit(ink, (left, y))
        y += ink.get_height()
    return row


def _paint(owner, registry, heading, rows, area):
    pg = owner.pg
    edge = min(44, max(26, area.w // 8))
    caption = face(owner, max(11, edge//3), bold=True)
    fade = area.w // 12
    height = 29
    painted = []
    for (iid, detail), count in rows:
        row = _row(owner, registry, iid, detail, count, area.w-fade, edge)
        if painted and height + row.get_height() > area.h:
            break
        painted.append(row)
        height += row.get_height()
    width = min(area.w, max(224, fade + max(row.get_width() for row in painted)))
    card = pg.Surface((width, min(area.h, height)), pg.SRCALPHA)
    # The right edge dissolves into the world, like the trailer captions.
    card.fill((7, 20, 19, 226))
    for i in range(fade):
        pg.draw.line(card, (7, 20, 19, 226*i//fade), (width-1-i, 0), (width-1-i, height))
    pg.draw.line(card, GOLD, (4, 6), (4, height-7), 2)
    diamond(pg, card, 5, 15, 4, GOLD)
    card.blit(caption.render(heading, True, (255,120,101) if heading=="DROPPED" else GOLD), (16, 7))
    y = 24
    for row in painted:
        card.blit(row, (0, y))
        y += row.get_height()
    return card, len(painted)


def draw_software(owner, registry):
    notice = owner._pickups
    now = owner.pg.time.get_ticks()
    frame = notice.frame(owner, registry, now)
    if frame:
        card, box, alpha = frame
        card.set_alpha(round(alpha*255))
        owner.screen.blit(card, box)


def draw_gpu(owner, registry):
    """Move and fade one retained texture without uploading the main HUD."""
    frame = owner._pickups.frame(owner, registry, owner.pg.time.get_ticks())
    if not frame:
        return
    card, box, alpha = frame
    layer = getattr(owner, '_pickup_layer', None)
    if layer is None:
        from worldseed.presentation.gl_ui_surface import GPUUICompositor
        layer = owner._pickup_layer = GPUUICompositor(owner._gl, *box.size)
    if card is not getattr(owner, '_pickup_card', None):
        layer.resize(*box.size)
        layer.texture.write(owner.pg.image.tobytes(card, 'RGBA'), alignment=1)
        owner._pickup_card = card
    output = owner._output_size
    sx, sy = output[0]/owner.width, output[1]/owner.height
    layer.present_cached((round(box.x*sx), round((owner.height-box.bottom)*sy),
                          round(box.w*sx), round(box.h*sy)), opacity=alpha)
    owner._gl.viewport = (0, 0, *output)
