"""Transient receipts for items the player actually put in their pack."""
from worldseed.sim.commands import FishingCommand, HarvestCommand, PickupCommand
from .field_style import CREAM, GOLD, diamond, face
from .layout import pickup_area

ENTER_MS = 210
HOLD_MS = 2400
EXIT_MS = 390
LIFETIME = ENTER_MS + HOLD_MS + EXIT_MS
MAX_ROWS = 24


def _heading(command):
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
        self.started = self.redraw_at = None
        self.card = self.key = None
        self.page_size = 3

    def _advance(self, now):
        if self.started is not None and now - self.started >= LIFETIME:
            for key in list(self.rows)[:self.page_size]:
                del self.rows[key]
            self.started = None

    def add(self, command, received, now):
        self._advance(now)
        heading = _heading(command)
        self.heading = heading if not self.rows or heading == self.heading else 'COLLECTED'
        for event in received:
            key = event.item_id, event.weight_g
            if key not in self.rows and len(self.rows) >= MAX_ROWS:
                del self.rows[next(iter(self.rows))]
            self.rows[key] = self.rows.get(key, 0) + event.amount
        if self.started is not None:
            self.started = max(self.started, now - ENTER_MS)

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
        edge = min(44, max(26, area.w // 8))
        self.page_size = max(1, min(3, (area.h-29)//edge))
        rows = tuple(self.rows.items())[:self.page_size]
        key = self.heading, rows, area.width, edge
        if key != self.key:
            self.card = _paint(owner, registry, self.heading, rows, area.width, edge)
            self.key = key
        box = self.card.get_rect(bottomleft=area.bottomleft)
        alpha = 1.
        if not owner._reduced_motion:
            progress = min(1., age / ENTER_MS, (LIFETIME - age) / EXIT_MS)
            alpha = progress * progress * (3 - 2 * progress)
            box.y += round(9 * (1 - alpha))
        if owner._reduced_motion:
            self.redraw_at = self.started + LIFETIME
        elif alpha == 1.:
            self.redraw_at = self.started + ENTER_MS + HOLD_MS + 1
        else:
            self.redraw_at = now + 50
        return self.card, box, alpha


def _paint(owner, registry, heading, rows, width, edge):
    pg = owner.pg
    height = 29 + len(rows) * edge
    caption = face(owner, max(11, edge//3), bold=True)
    text = face(owner, max(13, edge//2))
    amount = face(owner, max(13, edge//2), bold=True)
    lines = []
    for (iid, grams), count in rows:
        item = registry.items.get(iid)
        name = item.name if item else iid.split(':')[-1].replace('_', ' ').title()
        if grams and count == 1:
            name += f' · {grams/1000:.2f} kg'
        gain = amount.render(f'+{count}', True, GOLD)
        lines.append((iid, gain, name))
    longest = max(gain.get_width() + text.size(name)[0] for _, gain, name in lines)
    width = min(width, max(224, 36 + edge + longest + width//7))
    card = pg.Surface((width, height), pg.SRCALPHA)
    # The right edge dissolves into the world, like the trailer captions.
    fade = width // 7
    card.fill((7, 20, 19, 221))
    for i in range(fade):
        pg.draw.line(card, (7, 20, 19, 221*i//fade), (width-1-i, 0), (width-1-i, height))
    pg.draw.line(card, GOLD, (4, 6), (4, height-7), 2)
    diamond(pg, card, 5, 15, 4, GOLD)
    card.blit(caption.render(heading, True, GOLD), (16, 7))
    for i, (iid, gain, name) in enumerate(lines):
        y = 24 + i*edge + edge//2
        path = owner._visuals.resolve(owner._visuals.ref('items', iid))
        icon = owner._load_sprite(path, edge-3, edge-3)
        if icon:
            card.blit(icon, icon.get_rect(center=(15+edge//2, y)))
        x = 19 + edge
        card.blit(gain, gain.get_rect(midleft=(x, y)))
        x += gain.get_width() + 6
        label = owner._fit_ui_text(name, text, width-fade-x)
        ink = text.render(label, True, CREAM)
        card.blit(ink, ink.get_rect(midleft=(x, y)))
    return card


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
