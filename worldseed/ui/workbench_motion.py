"""One short, interruptible discovery effect owned by the workbench view."""
from __future__ import annotations

from dataclasses import dataclass


def _ease(t):
    t = max(0., min(1., t))
    return t * t * (3 - 2 * t)


@dataclass(slots=True)
class DiscoveryMotion:
    samples: tuple[str, ...]
    placement: int | None = None
    started: int | None = None
    next_frame: int | None = None

    def paint(self, term, slots, result, now: int) -> bool:
        """Use current geometry on every draw. The final frame is the normal UI."""
        if self.started is None:
            self.started = now
        duration = 120 if self.placement is not None else 260
        t = (now - self.started) / duration
        if not 0 <= t < 1:
            return False
        self.next_frame = min(self.started + duration, now + 16)
        pg = term.pg
        if self.placement is not None:
            if not 0 <= self.placement < len(slots):
                return False
            # The normal slot already shows the placed item and updated count.
            inset = round(5 * (1 - t) ** 2)
            rect = slots[self.placement].inflate(-2 * inset, -2 * inset)
            pg.draw.rect(term.screen, term._theme['accent'], rect, 2, border_radius=5)
            return True
        if not result or not slots:
            return False
        # Merge along the slot row, then follow its left gutter so the lesson
        # and controls remain readable. A single spark finishes the stroke.
        gutter = slots[0].left - 16
        if t < .4:
            u = _ease(t / .4)
            size = round(34 - 18 * u)
            for iid, slot in zip(self.samples, slots):
                sprite = pg.Rect(0, 0, size, size)
                sprite.center = round(slot.centerx + (gutter - slot.centerx) * u), slot.centery
                term._panel_item_icon(iid, sprite)
        elif t < .9:
            for radius, age in ((1, .08), (2, .04), (3, 0)):
                x = gutter + (result.centerx - gutter) * _ease((t - age - .72) / .18)
                y = slots[0].centery + (result.centery - slots[0].centery) * _ease((t - age - .4) / .38)
                pg.draw.circle(term.screen, term._theme['accent'], (round(x), round(y)), radius)
        if t >= .8:
            inset = round(4 * (1 - t) / .2)
            pg.draw.rect(term.screen, term._theme['good'], result.inflate(-2 * inset, -2 * inset),
                         1, border_radius=6)
        return True
